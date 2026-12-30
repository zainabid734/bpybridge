"""Scene operations executed on Blender's main thread.

Every RPC method is a plain function registered with ``@handler(name)``.
Handlers receive keyword arguments and must return JSON-serialisable data.
Raise :class:`OpError` for user-facing failures (reported cleanly to the agent).
"""

from __future__ import annotations

from array import array
import base64
import collections
import contextlib
import difflib
import importlib.util
import io
import json
import math
import os
import random
import shutil
import tempfile
import time
import traceback
import uuid

import bmesh  # noqa: F401  (exposed to run_python globals)
import bpy
import mathutils
from mathutils import Vector

from . import bridge
from .prefs import get_prefs

HANDLERS = {}
MAX_STDOUT_CHARS = 60000
MATERIAL_TYPES = {
    "MESH", "CURVE", "SURFACE", "FONT", "META", "CURVES", "POINTCLOUD", "VOLUME",
    "GPENCIL", "GREASEPENCIL",  # "GREASEPENCIL" replaced "GPENCIL" in Blender 4.3
}


class OpError(Exception):
    """User-facing error: reported back to the agent without a traceback."""


def handler(name):
    def deco(fn):
        HANDLERS[name] = fn
        return fn

    return deco


def execute(method, params):
    """Run one RPC method and wrap the outcome in a JSON-friendly envelope."""
    fn = HANDLERS.get(method)
    if fn is None:
        return _fail("UnknownMethod", f"Unknown method '{method}'. Available: {', '.join(sorted(HANDLERS))}")
    try:
        result = fn(**params)
        return {"ok": True, "result": _jsonable(result)}
    except OpError as exc:
        return _fail("OpError", str(exc))
    except TypeError as exc:
        return _fail("BadParams", f"{exc}. Check the tool's input schema for supported parameters.")
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": {"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc()},
        }


def _fail(kind, message):
    return {"ok": False, "error": {"type": kind, "message": message}}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _jsonable(value, depth=0):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if depth > 12:
        return str(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v, depth + 1) for v in value]
    try:  # mathutils Vector / Euler / Matrix / Color, numpy arrays, ...
        return [_jsonable(v, depth + 1) for v in value]
    except TypeError:
        return str(value)


def _r(vec, nd=4):
    return [round(float(v), nd) for v in vec]


def _vec3(value, name):
    try:
        vals = [float(v) for v in value]
    except (TypeError, ValueError):
        raise OpError(f"'{name}' must be a list of three numbers [x, y, z], got: {value!r}")
    if len(vals) != 3:
        raise OpError(f"'{name}' must have exactly 3 numbers [x, y, z], got {len(vals)}.")
    if not all(math.isfinite(v) for v in vals):
        raise OpError(f"'{name}' contains a non-finite number: {value!r}")
    return vals


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _parse_color(value, name="color"):
    """Return linear RGBA floats.

    Accepts '#rgb', '#rrggbb', '#rrggbbaa' (sRGB hex, converted to linear),
    'r,g,b[,a]' or [r,g,b[,a]] (linear floats 0-1; values > 1 are treated as
    0-255 sRGB bytes).
    """
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("#"):
            h = s[1:]
            if len(h) == 3:
                h = "".join(ch * 2 for ch in h)
            elif len(h) == 4:
                h = "".join(ch * 2 for ch in h)
            if len(h) not in (6, 8) or any(ch not in "0123456789abcdefABCDEF" for ch in h):
                raise OpError(f"Invalid {name} '{value}'. Use '#rgb', '#rrggbb' or '#rrggbbaa'.")
            vals = [int(h[i:i + 2], 16) / 255.0 for i in range(0, len(h), 2)]
            if len(vals) == 3:
                vals.append(1.0)
            return tuple(_srgb_to_linear(c) for c in vals[:3]) + (vals[3],)
        parts = [p.strip() for p in s.split(",")]
        if len(parts) in (3, 4):
            try:
                value = [float(p) for p in parts]
            except ValueError:
                raise OpError(f"Invalid {name} '{value}'. Use hex like '#ff8800' or a list [r, g, b].")
        else:
            raise OpError(f"Invalid {name} '{value}'. Use hex like '#ff8800' or a list [r, g, b].")
    if isinstance(value, (list, tuple)):
        try:
            vals = [float(v) for v in value]
        except (TypeError, ValueError):
            raise OpError(f"Invalid {name} {value!r}: expected numbers.")
        if len(vals) == 3:
            vals.append(1.0)
        if len(vals) != 4:
            raise OpError(f"Invalid {name} {value!r}: expected 3 or 4 numbers.")
        if any(v > 1.0 for v in vals[:3]):  # treat as 0-255 sRGB bytes
            srgb = [min(max(v, 0.0), 255.0) / 255.0 for v in vals[:3]]
            return tuple(_srgb_to_linear(c) for c in srgb) + (min(max(vals[3], 0.0), 1.0),)
        return (min(max(vals[0], 0.0), 1.0), min(max(vals[1], 0.0), 1.0), min(max(vals[2], 0.0), 1.0), min(max(vals[3], 0.0), 1.0))
    raise OpError(f"Unsupported {name} value: {value!r}")


def _scene():
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        wm = bpy.context.window_manager
        if wm is not None and wm.windows:
            scene = wm.windows[0].scene
    if scene is None:
        raise OpError("No active scene.")
    return scene


def _view_layer():
    try:
        vl = bpy.context.view_layer
        if vl is not None:
            return vl
    except Exception:  # noqa: BLE001
        pass
    return _scene().view_layers[0]


def _get_object(name):
    ob = bpy.data.objects.get(name) if isinstance(name, str) else None
    if ob is None:
        names = [o.name for o in bpy.data.objects]
        close = difflib.get_close_matches(str(name), names, n=3, cutoff=0.5)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        raise OpError(
            f"Object '{name}' not found.{hint} Existing objects: {', '.join(names[:30]) or '(none)'}. "
            "Use get_scene_info to list objects."
        )
    return ob


def _get_material(name):
    mat = bpy.data.materials.get(name) if isinstance(name, str) else None
    if mat is None:
        names = [m.name for m in bpy.data.materials]
        close = difflib.get_close_matches(str(name), names, n=3, cutoff=0.5)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        raise OpError(
            f"Material '{name}' not found.{hint} Existing materials: {', '.join(names[:30]) or '(none)'}. "
            "Create it first with create_material."
        )
    return mat


def _output_dir():
    prefs = get_prefs()
    raw = (prefs.output_dir if prefs is not None else "") or ""
    raw = bpy.path.abspath(raw).strip()
    if raw:
        path = raw
    else:
        path = os.path.join(tempfile.gettempdir(), "shadevane")
    os.makedirs(path, exist_ok=True)
    return path


def _resolve_path(filepath, default_name):
    out_dir = _output_dir()
    raw = str(filepath).strip() if filepath else ""
    if not raw:
        return os.path.join(out_dir, default_name)
    raw = bpy.path.abspath(raw)
    if not os.path.isabs(raw):
        raw = os.path.join(out_dir, raw)
    raw = os.path.normpath(raw)
    parent = os.path.dirname(raw)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return raw


def _ensure_object_mode():
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
    except Exception:  # noqa: BLE001
        pass


def _update_view():
    """Flush pending transform changes so dimensions / bound boxes are current."""
    try:
        _view_layer().update()
    except Exception:  # noqa: BLE001
        pass


def _get_or_create_collection(name):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        _scene().collection.children.link(coll)
    return coll


def _link_object(ob, collection=None):
    coll = _get_or_create_collection(collection) if collection else _scene().collection
    coll.objects.link(ob)


def _move_to_collection(ob, name):
    coll = _get_or_create_collection(name)
    if coll.name not in [c.name for c in ob.users_collection]:
        coll.objects.link(ob)
    for other in list(ob.users_collection):
        if other.name != coll.name:
            other.objects.unlink(ob)


def _select_only(ob):
    try:
        vl = _view_layer()
        for o in vl.objects:
            o.select_set(False)
        ob.select_set(True)
        vl.objects.active = ob
    except Exception:  # noqa: BLE001
        pass


def _look_rotation(location, target):
    direction = Vector(target) - Vector(location)
    if direction.length < 1e-9:
        return [0.0, 0.0, 0.0]
    return list(direction.to_track_quat("-Z", "Y").to_euler())


def _object_summary(ob):
    return {
        "name": ob.name,
        "type": ob.type,
        "location": _r(ob.location),
        "rotation_euler_deg": [round(math.degrees(a), 2) for a in ob.rotation_euler],
        "scale": _r(ob.scale),
        "dimensions": _r(ob.dimensions),
        "materials": [s.material.name for s in ob.material_slots if s.material],
        "modifiers": [m.type for m in ob.modifiers],
        "parent": ob.parent.name if ob.parent else None,
    }


def _modifier_props(mod):
    out = {}
    for prop in mod.bl_rna.properties:
        key = prop.identifier
        if key in {"rna_type", "name", "type"} or prop.is_readonly:
            continue
        if prop.type in {"INT", "FLOAT", "BOOLEAN", "STRING", "ENUM"}:
            try:
                out[key] = _jsonable(getattr(mod, key))
            except Exception:  # noqa: BLE001
                pass
    return out


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def _principled(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for node in nt.nodes:
        if node.type == "BSDF_PRINCIPLED":
            return node
    node = nt.nodes.new("ShaderNodeBsdfPrincipled")
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(node.outputs[0], out.inputs["Surface"])
    return node


def _set_socket(node, names, value):
    """Set the first Principled input that exists (names differ across versions)."""
    for name in (names if isinstance(names, (tuple, list)) else (names,)):
        sock = node.inputs.get(name)
        if sock is None:
            continue
        try:
            sock.default_value = value
            return True
        except (TypeError, ValueError):
            continue
    return False


def _configure_material(
    mat, color=None, metallic=None, roughness=None, emission=None, emission_strength=None,
    alpha=None, transmission=None, ior=None, coat=None, sheen=None, specular=None,
):
    node = _principled(mat)
    if color is not None:
        rgba = _parse_color(color)
        _set_socket(node, "Base Color", rgba)
        mat.diffuse_color = rgba
    if metallic is not None:
        _set_socket(node, "Metallic", float(metallic))
        mat.metallic = float(metallic)
    if roughness is not None:
        _set_socket(node, "Roughness", float(roughness))
        mat.roughness = float(roughness)
    if emission is not None:
        _set_socket(node, ("Emission Color", "Emission"), _parse_color(emission))
        if emission_strength is None:
            _set_socket(node, "Emission Strength", 1.0)
    if emission_strength is not None:
        _set_socket(node, "Emission Strength", float(emission_strength))
    if alpha is not None:
        _set_socket(node, "Alpha", float(alpha))
        if float(alpha) < 1.0:
            try:
                mat.blend_method = "BLEND"
            except Exception:  # noqa: BLE001
                pass
    if transmission is not None:
        _set_socket(node, ("Transmission Weight", "Transmission"), float(transmission))
    if ior is not None:
        _set_socket(node, "IOR", float(ior))
    if coat is not None:
        _set_socket(node, ("Coat Weight", "Clearcoat"), float(coat))
    if sheen is not None:
        _set_socket(node, ("Sheen Weight", "Sheen"), float(sheen))
    if specular is not None:
        _set_socket(node, ("Specular IOR Level", "Specular"), float(specular))


def _material_summary(mat):
    node = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if mat.node_tree else None
    out = {"name": mat.name, "users": mat.users, "use_nodes": bool(mat.use_nodes)}
    if node is not None:
        def _sock(*names):
            for n in names:
                s = node.inputs.get(n)
                if s is not None:
                    try:
                        v = s.default_value
                        return _r(v) if hasattr(v, "__len__") else round(float(v), 4)
                    except (TypeError, ValueError):
                        return None
            return None

        out.update(
            {
                "base_color": _sock("Base Color"),
                "metallic": _sock("Metallic"),
                "roughness": _sock("Roughness"),
                "emission_color": _sock("Emission Color", "Emission"),
                "emission_strength": _sock("Emission Strength"),
                "alpha": _sock("Alpha"),
            }
        )
    return out


def _build_material(name, **kwargs):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    _configure_material(mat, **kwargs)
    return mat


def _ensure_material(spec, default_name):
    """Turn a tool's 'material' argument (name, hex colour or rgb list) into a material."""
    if isinstance(spec, str):
        s = spec.strip()
        existing = bpy.data.materials.get(s)
        if existing is not None:
            return existing
        if s.startswith("#"):
            return _build_material(default_name, color=s)
        return _build_material(s)
    return _build_material(default_name, color=spec)


def _apply_material_spec(ob, spec):
    mat = _ensure_material(spec, f"{ob.name}_mat")
    if ob.type in MATERIAL_TYPES and ob.data is not None and hasattr(ob.data, "materials"):
        ob.data.materials.clear()
        ob.data.materials.append(mat)


@handler("create_material")
def op_create_material(
    name="Material", color="#cccccc", metallic=None, roughness=None, emission=None,
    emission_strength=None, alpha=None, transmission=None, ior=None, coat=None,
    sheen=None, specular=None,
):
    """Create (or update) a Principled BSDF material."""
    if not isinstance(name, str) or not name.strip():
        raise OpError("Material 'name' must be a non-empty string.")
    existed = name in bpy.data.materials
    mat = _build_material(
        name, color=color, metallic=metallic, roughness=roughness, emission=emission,
        emission_strength=emission_strength, alpha=alpha, transmission=transmission,
        ior=ior, coat=coat, sheen=sheen, specular=specular,
    )
    summary = _material_summary(mat)
    summary["updated_existing"] = existed
    return summary


@handler("assign_material")
def op_assign_material(object, material):
    """Assign a material to an object (replaces its material slots)."""
    ob = _get_object(object)
    mat = _get_material(material)
    if ob.type not in MATERIAL_TYPES or ob.data is None or not hasattr(ob.data, "materials"):
        raise OpError(f"Object '{ob.name}' ({ob.type}) cannot hold materials.")
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    return _object_summary(ob)


# ---------------------------------------------------------------------------
# Scene inspection
# ---------------------------------------------------------------------------

@handler("ping")
def op_ping():
    out = {
        "pong": True,
        "bridge_version": bridge.VERSION,
        "blender_version": bpy.app.version_string,
        "background": bool(bpy.app.background),
        "file": bpy.data.filepath or None,
        "scene": _scene().name,
    }
    restore = bridge._state.last_restore
    if restore is not None:
        out["last_restore"] = restore
    return out


@handler("get_scene_info")
def op_get_scene_info(detail="summary", max_objects=200):
    """Describe the current scene."""
    scene = _scene()
    _update_view()
    detail = "full" if str(detail).lower() == "full" else "summary"
    max_objects = max(1, int(max_objects))
    all_objects = list(scene.objects)
    objs = []
    for ob in all_objects[:max_objects]:
        entry = _object_summary(ob)
        if detail == "full":
            entry["collections"] = [c.name for c in ob.users_collection]
            entry["hide_render"] = bool(ob.hide_render)
            entry["hide_viewport"] = bool(ob.hide_viewport)
            entry["modifiers"] = [
                dict(
                    {"name": m.name, "type": m.type},
                    **({"node_group": m.node_group.name} if m.type == "NODES" and m.node_group else {}),
                )
                for m in ob.modifiers
            ]
            if ob.type == "MESH" and ob.data is not None:
                entry["mesh"] = {
                    "vertices": len(ob.data.vertices),
                    "edges": len(ob.data.edges),
                    "polygons": len(ob.data.polygons),
                    "uv_layers": [uv.name for uv in ob.data.uv_layers],
                }
            elif ob.type == "LIGHT" and ob.data is not None:
                entry["light"] = {"type": ob.data.type, "energy": round(float(ob.data.energy), 3), "color": _r(ob.data.color)}
            elif ob.type == "CAMERA" and ob.data is not None:
                entry["camera"] = {"type": ob.data.type, "lens": round(float(ob.data.lens), 3)}
        objs.append(entry)
    vl = _view_layer()
    active = vl.objects.active.name if getattr(vl.objects, "active", None) else None
    selected = []
    try:
        selected = [o.name for o in vl.objects if o.select_get()]
    except Exception:  # noqa: BLE001
        pass
    return {
        "file": bpy.data.filepath or None,
        "is_dirty": bool(bpy.data.is_dirty),
        "scene": scene.name,
        "object_count": len(all_objects),
        "objects": objs,
        "truncated": len(all_objects) > max_objects,
        "active_object": active,
        "selected_objects": selected,
        "collections": [c.name for c in bpy.data.collections],
        "materials": [m.name for m in bpy.data.materials],
        "images": [i.name for i in bpy.data.images if i.name not in {"Render Result", "Viewer Node"}],
        "world": scene.world.name if scene.world else None,
        "unit_system": scene.unit_settings.system,
        "unit_scale": round(float(scene.unit_settings.scale_length), 4),
        "render": _render_settings(scene),
    }


@handler("get_blender_capabilities")
def op_get_blender_capabilities():
    """Report the Blender studio: version, engines, devices, add-ons, nodes and Python modules."""
    scene = _scene()
    try:
        engines = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    except Exception:  # noqa: BLE001
        engines = [scene.render.engine]
    # Add-ons such as Cycles register engines dynamically; static enum_items misses them.
    for cls in getattr(bpy.types.RenderEngine, "__subclasses__", lambda: ())():
        ident = getattr(cls, "bl_idname", None)
        if ident and ident not in engines:
            engines.append(ident)
    if not engines:
        engines = [scene.render.engine]

    addons = []
    for addon in bpy.context.preferences.addons:
        entry = {"module": getattr(addon, "module", None), "name": None, "version": None}
        try:
            bl_info = getattr(addon, "bl_info", None)
            if not bl_info and entry["module"]:
                bl_info = getattr(importlib.import_module(entry["module"]), "bl_info", None)
            if isinstance(bl_info, dict):
                entry["name"] = bl_info.get("name")
                ver = bl_info.get("version")
                if ver:
                    entry["version"] = ".".join(str(v) for v in ver)
        except Exception:  # noqa: BLE001
            pass
        addons.append(entry)

    cycles = {"compute_device_type": None, "types": [], "devices": []}
    try:
        cp = bpy.context.preferences.addons.get("cycles")
        if cp is not None and getattr(cp, "preferences", None) is not None:
            cprefs = cp.preferences
            cycles["compute_device_type"] = getattr(cprefs, "compute_device_type", None)
            devs = list(getattr(cprefs, "devices", []) or [])
            cycles["types"] = sorted({str(d.type) for d in devs})
            cycles["devices"] = [
                {"name": getattr(d, "name", ""), "type": str(d.type), "use": bool(getattr(d, "use", False))}
                for d in devs
            ]
    except Exception:  # noqa: BLE001
        pass

    modules = {}
    for name in ("numpy", "PIL", "scipy", "requests"):
        try:
            modules[name] = importlib.util.find_spec(name) is not None
        except Exception:  # noqa: BLE001
            modules[name] = False

    prefs = get_prefs()
    scene_has_nodes = hasattr(scene, "use_nodes") or hasattr(scene, "compositing_node_group")
    return {
        "blender_version": bpy.app.version_string,
        "blender_version_tuple": list(bpy.app.version),
        "background": bool(bpy.app.background),
        "render_engines": engines,
        "active_engine": scene.render.engine,
        "cycles": cycles,
        "enabled_addons": addons,
        "node_groups": [ng.name for ng in bpy.data.node_groups],
        "capabilities": {
            "geometry_nodes": hasattr(bpy.types, "GeometryNodeTree"),
            "shader_nodes": hasattr(bpy.types, "ShaderNodeTree"),
            "compositor": bool(scene_has_nodes),
            "grease_pencil": hasattr(bpy.types, "GreasePencil") or hasattr(bpy.types, "GreasePencilv3"),
            "video_output": hasattr(scene.render, "ffmpeg") or hasattr(bpy.types, "FFmpegSettings"),
            "run_python": bool(prefs is not None and prefs.allow_python),
        },
        "python_modules": modules,
        "bridge_version": bridge.VERSION,
    }


# ---------------------------------------------------------------------------
# Arbitrary Python
# ---------------------------------------------------------------------------

@handler("run_python")
def op_run_python(code, description=None):
    """Execute Python inside Blender with stdout captured and `result` returned."""
    prefs = get_prefs()
    if prefs is not None and not prefs.allow_python:
        raise OpError(
            "The 'run_python' tool is disabled. Enable 'Allow run_python tool' in "
            "Edit > Preferences > Add-ons > Shadevane, or use the high-level tools."
        )
    if not isinstance(code, str) or not code.strip():
        raise OpError("'code' must be a non-empty string of Python source.")
    ns = {
        "__name__": "__blender_agent__",
        "bpy": bpy,
        "bmesh": bmesh,
        "mathutils": mathutils,
        "Vector": mathutils.Vector,
        "Euler": mathutils.Euler,
        "Matrix": mathutils.Matrix,
        "math": math,
        "json": json,
        "random": random,
        "os": os,
        "time": time,
        "result": None,
    }
    buf = io.StringIO()
    started = time.time()
    try:
        compiled = compile(code, "<agent>", "exec")
    except SyntaxError as exc:
        raise OpError(f"SyntaxError: {exc.msg} (line {exc.lineno})\n{exc.text or ''}")
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            exec(compiled, ns)  # noqa: S102 - executing agent code is the point of this tool
        except SystemExit as exc:
            raise OpError(
                f"Code called sys.exit({exc.code!r}); ignored to keep Blender alive.\n--- stdout ---\n{buf.getvalue()}"
            )
        except Exception as exc:  # noqa: BLE001
            raise OpError(
                f"{type(exc).__name__}: {exc}\n\n--- traceback ---\n{traceback.format_exc(limit=12)}"
                f"\n--- stdout ---\n{buf.getvalue()}"
            )
    stdout = buf.getvalue()
    if len(stdout) > MAX_STDOUT_CHARS:
        stdout = stdout[:MAX_STDOUT_CHARS] + f"\n... [truncated {len(stdout) - MAX_STDOUT_CHARS} chars]"
    out = {"stdout": stdout, "execution_time_s": round(time.time() - started, 3)}
    if ns.get("result") is not None:
        out["result"] = ns["result"]
    return out


# ---------------------------------------------------------------------------
# Objects
# ---------------------------------------------------------------------------

_PRIMITIVE_OPS = {
    "cube": ("primitive_cube_add", ("size",)),
    "plane": ("primitive_plane_add", ("size",)),
    "sphere": ("primitive_uv_sphere_add", ("radius", "segments", "ring_count")),
    "uv_sphere": ("primitive_uv_sphere_add", ("radius", "segments", "ring_count")),
    "ico_sphere": ("primitive_ico_sphere_add", ("radius", "subdivisions")),
    "cylinder": ("primitive_cylinder_add", ("radius", "depth", "vertices", "end_fill_type")),
    "cone": ("primitive_cone_add", ("radius1", "radius2", "depth", "vertices", "end_fill_type")),
    "torus": ("primitive_torus_add", ("major_radius", "minor_radius", "major_segments", "minor_segments")),
    "monkey": ("primitive_monkey_add", ("size",)),
}


@handler("create_primitive")
def op_create_primitive(
    type="cube", name=None, location=None, rotation=None, scale=None, material=None,
    collection=None, shade_smooth=False, **shape,
):
    """Add a primitive mesh object and return its summary."""
    kind = str(type).lower().strip()
    if kind not in _PRIMITIVE_OPS:
        raise OpError(f"Unknown primitive type '{type}'. Supported: {', '.join(sorted(_PRIMITIVE_OPS))}.")
    op_name, allowed = _PRIMITIVE_OPS[kind]
    kwargs = {}
    for key, value in shape.items():
        if value is None:
            continue
        if key not in allowed:
            raise OpError(f"Parameter '{key}' is not supported for '{kind}'. Supported shape parameters: {', '.join(allowed)}.")
        kwargs[key] = value
    if location is not None:
        kwargs["location"] = _vec3(location, "location")
    if rotation is not None:
        kwargs["rotation"] = [math.radians(a) for a in _vec3(rotation, "rotation")]
    _ensure_object_mode()
    before = {o.name for o in bpy.data.objects}
    result = getattr(bpy.ops.mesh, op_name)(**kwargs)
    if "FINISHED" not in result:
        raise OpError(f"Blender refused to create the primitive (operator result: {sorted(result)}).")
    new_objects = [o for o in bpy.data.objects if o.name not in before]
    if not new_objects:
        raise OpError("The primitive operator ran but no new object appeared.")
    ob = new_objects[0]
    if name:
        ob.name = str(name)
    if scale is not None:
        if isinstance(scale, (int, float)):
            scale = [scale, scale, scale]
        ob.scale = _vec3(scale, "scale")
    if collection:
        _move_to_collection(ob, collection)
    if material is not None:
        _apply_material_spec(ob, material)
    if shade_smooth and ob.type == "MESH":
        for poly in ob.data.polygons:
            poly.use_smooth = True
    _select_only(ob)
    _update_view()
    return _object_summary(ob)


@handler("modify_object")
def op_modify_object(
    name, location=None, rotation=None, scale=None, rename=None, hide_render=None,
    hide_viewport=None, shade_smooth=None,
):
    """Change an object's transform, name or visibility."""
    ob = _get_object(name)
    if location is not None:
        ob.location = _vec3(location, "location")
    if rotation is not None:
        ob.rotation_euler = [math.radians(a) for a in _vec3(rotation, "rotation")]
    if scale is not None:
        if isinstance(scale, (int, float)):
            scale = [scale, scale, scale]
        ob.scale = _vec3(scale, "scale")
    if hide_render is not None:
        ob.hide_render = bool(hide_render)
    if hide_viewport is not None:
        ob.hide_viewport = bool(hide_viewport)
    if shade_smooth is not None and ob.type == "MESH":
        for poly in ob.data.polygons:
            poly.use_smooth = bool(shade_smooth)
    if rename:
        ob.name = str(rename)
        if ob.data is not None and hasattr(ob.data, "name"):
            try:
                ob.data.name = str(rename)
            except Exception:  # noqa: BLE001
                pass
    _update_view()
    return _object_summary(ob)


# ---------------------------------------------------------------------------
# Animation (0.6.0)
# ---------------------------------------------------------------------------

_KEYFRAME_CHANNELS = {
    "location": "location", "loc": "location",
    "rotation": "rotation_euler", "rotation_euler": "rotation_euler", "rot": "rotation_euler",
    "scale": "scale",
}
_KEYFRAME_INTERPOLATION = ("BEZIER", "LINEAR", "CONSTANT")


def _object_fcurves(ob):
    """Every F-curve animating ``ob``, across legacy and layered (Blender 4.4+) actions."""
    anim = getattr(ob, "animation_data", None)
    action = getattr(anim, "action", None) if anim is not None else None
    if action is None:
        return []
    try:
        curves = list(action.fcurves)
    except Exception:  # noqa: BLE001
        curves = []
    if not curves:  # 4.4+: curves live in a layer -> strip -> channelbag
        for layer in getattr(action, "layers", []):
            for strip in getattr(layer, "strips", []):
                for bag in getattr(strip, "channelbags", []):
                    try:
                        curves.extend(bag.fcurves)
                    except Exception:  # noqa: BLE001
                        pass
    return curves


def _channel_keyframes(ob, path):
    frames = []
    for fc in _object_fcurves(ob):
        if fc.data_path == path:
            frames.extend(int(round(kp.co.x)) for kp in fc.keyframe_points)
    return sorted(set(frames))


def _set_keyframe_interpolation(ob, path, frame, interpolation):
    for fc in _object_fcurves(ob):
        if fc.data_path != path:
            continue
        for kp in fc.keyframe_points:
            if abs(kp.co.x - float(frame)) < 1e-6:
                kp.interpolation = interpolation
        fc.update()


@handler("keyframe_object")
def op_keyframe_object(
    name, frame, value=None, channel="location", interpolation="BEZIER", delete=False,
):
    """Insert (or delete) a keyframe on an object's location, rotation_euler or scale."""
    ob = _get_object(name)
    ch = str(channel).lower().strip()
    if ch not in _KEYFRAME_CHANNELS:
        raise OpError(f"Unknown channel '{channel}'. Choose from: location, rotation_euler, scale.")
    path = _KEYFRAME_CHANNELS[ch]
    interp = str(interpolation).upper().strip()
    if interp not in _KEYFRAME_INTERPOLATION:
        raise OpError(
            f"Unknown interpolation '{interpolation}'. Choose from: {', '.join(_KEYFRAME_INTERPOLATION)}."
        )
    try:
        fr = int(frame)
    except (TypeError, ValueError):
        raise OpError(f"'frame' must be an integer, got: {frame!r}")

    if delete:
        removed = 0
        for fc in _object_fcurves(ob):
            if fc.data_path != path:
                continue
            for kp in list(fc.keyframe_points):
                if abs(kp.co.x - float(fr)) < 1e-6:
                    fc.keyframe_points.remove(kp)
                    removed += 1
            fc.update()
        if not removed:
            existing = _channel_keyframes(ob, path)
            hint = f" Existing {path} keyframes: {existing}." if existing else f" No {path} keyframes on '{ob.name}'."
            raise OpError(f"No {path} keyframe at frame {fr} on '{ob.name}'.{hint}")
        _update_view()
        return {
            "object": ob.name,
            "channel": path,
            "deleted_frame": fr,
            "keyframes": _channel_keyframes(ob, path),
        }

    if value is None:
        raise OpError("'value' is required to insert a keyframe (pass delete=true to remove one).")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        scalar = float(value)
        if path == "scale":
            vec = [scalar, scalar, scalar]
        elif path == "rotation_euler":
            vec = [0.0, 0.0, math.radians(scalar)]  # single number = rotation about Z, in degrees
        else:
            raise OpError("'value' for location must be [x, y, z].")
    else:
        vec = _vec3(value, "value")
        if path == "rotation_euler":
            vec = [math.radians(a) for a in vec]
    setattr(ob, path, vec)
    try:
        inserted = ob.keyframe_insert(data_path=path, frame=fr)
    except RuntimeError as exc:
        raise OpError(f"Could not insert a keyframe on '{ob.name}': {exc}")
    if inserted is False:
        raise OpError(f"Blender refused to keyframe {path} on '{ob.name}'.")
    _set_keyframe_interpolation(ob, path, fr, interp)
    _update_view()
    out = {
        "object": ob.name,
        "channel": path,
        "frame": fr,
        "value": _r(vec),  # the keyed value; the live property re-evaluates at the current frame
        "interpolation": interp,
        "keyframes": _channel_keyframes(ob, path),
    }
    if path == "rotation_euler":
        out["value_deg"] = [round(math.degrees(a), 2) for a in vec]
    return out


@handler("delete_objects")
def op_delete_objects(names, include_children=False, auto_checkpoint=False):
    """Delete objects by name, optionally after saving an automatic checkpoint copy."""
    if isinstance(names, str):
        names = [names]
    if not names:
        raise OpError("Provide at least one object name in 'names'.")
    not_found = []
    targets = []
    seen = set()
    for name in names:
        ob = bpy.data.objects.get(name)
        if ob is None:
            not_found.append(name)
            continue
        group = [ob]
        if include_children:
            stack = list(ob.children)
            while stack:
                child = stack.pop()
                group.append(child)
                stack.extend(child.children)
        for target in group:
            if target.name in bpy.data.objects and target.name not in seen:
                seen.add(target.name)
                targets.append(target)
    if not targets:
        raise OpError(f"No objects deleted. Not found: {', '.join(not_found)}. Use get_scene_info to list object names.")
    checkpoint = _maybe_auto_checkpoint("before_delete", auto_checkpoint, "delete_objects")
    deleted = []
    for target in targets:
        if target.name not in bpy.data.objects:
            continue
        label = target.name
        bpy.data.objects.remove(target, do_unlink=True)
        deleted.append(label)
    out = {"deleted": deleted, "not_found": not_found, "remaining_objects": len(_scene().objects)}
    if checkpoint:
        out["auto_checkpoint"] = checkpoint
    return out


@handler("add_modifier")
def op_add_modifier(object, type, name=None, params=None):
    """Add a modifier to an object and optionally set its properties."""
    ob = _get_object(object)
    mod_type = str(type).upper().strip()
    try:
        mod = ob.modifiers.new(name=name or mod_type.title(), type=mod_type)
    except (TypeError, RuntimeError) as exc:
        valid = [i.identifier for i in bpy.types.Modifier.bl_rna.properties["type"].enum_items]
        raise OpError(f"Could not add modifier '{type}': {exc}. Valid types: {', '.join(valid)}")
    warnings = []
    for key, value in (params or {}).items():
        if not hasattr(mod, key):
            warnings.append(f"'{key}' is not a property of the {mod_type} modifier")
            continue
        try:
            current = getattr(mod, key)
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int) and not isinstance(current, bool):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
            setattr(mod, key, value)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Could not set '{key}': {exc}")
    _update_view()
    out = _object_summary(ob)
    out["modifier"] = {"name": mod.name, "type": mod.type, "properties": _modifier_props(mod)}
    if warnings:
        out["warnings"] = warnings
    return out


@handler("select_objects")
def op_select_objects(names=None, active=None, deselect_all=True):
    """Select objects and/or set the active object."""
    if names is None and active is None:
        raise OpError("Provide 'names' and/or 'active'.")
    vl = _view_layer()
    if deselect_all:
        for ob in vl.objects:
            try:
                ob.select_set(False)
            except Exception:  # noqa: BLE001
                pass
    selected = []
    try:
        for name in (names or []):
            ob = _get_object(name)
            ob.select_set(True)
            selected.append(ob.name)
        if active is not None:
            ob = _get_object(active)
            vl.objects.active = ob
            if ob.name not in selected:
                selected.append(ob.name)
    except RuntimeError as exc:
        raise OpError(f"Could not select object: {exc}")
    current = vl.objects.active
    return {"selected": selected, "active": current.name if current else None}


# ---------------------------------------------------------------------------
# Cameras and lights
# ---------------------------------------------------------------------------

@handler("create_camera")
def op_create_camera(name="Camera", location=None, look_at=None, rotation=None, lens=50.0, make_active=True, collection=None):
    """Create a camera aimed at a target (or with an explicit rotation)."""
    scene = _scene()
    loc = _vec3(location if location is not None else [7.0, -7.0, 5.0], "location")
    cam_data = bpy.data.cameras.new(str(name))
    cam_data.lens = float(lens)
    ob = bpy.data.objects.new(str(name), cam_data)
    _link_object(ob, collection)
    ob.location = loc
    if rotation is not None:
        ob.rotation_euler = [math.radians(a) for a in _vec3(rotation, "rotation")]
    elif look_at is not None:
        ob.rotation_euler = _look_rotation(loc, _vec3(look_at, "look_at"))
    if make_active or scene.camera is None:
        scene.camera = ob
    out = _object_summary(ob)
    out["camera"] = {"lens": round(float(cam_data.lens), 3), "is_scene_camera": scene.camera == ob}
    return out


_LIGHT_TYPES = {"POINT", "SUN", "SPOT", "AREA"}


@handler("add_light")
def op_add_light(
    type="POINT", name=None, location=None, look_at=None, rotation=None, energy=None,
    color="#ffffff", size=None, spot_size_deg=None, collection=None,
):
    """Create a light (POINT, SUN, SPOT or AREA)."""
    kind = str(type).upper().strip()
    if kind not in _LIGHT_TYPES:
        raise OpError(f"Unknown light type '{type}'. Supported: {', '.join(sorted(_LIGHT_TYPES))}.")
    loc = _vec3(location if location is not None else [4.0, -4.0, 6.0], "location")
    label = str(name) if name else f"{kind.title()}Light"
    data = bpy.data.lights.new(label, kind)
    data.energy = float(energy) if energy is not None else (3.0 if kind == "SUN" else 1000.0)
    data.color = _parse_color(color)[:3]
    if kind == "AREA" and size is not None:
        data.size = float(size)
    elif kind in {"POINT", "SPOT"} and size is not None:
        data.shadow_soft_size = float(size)
    if kind == "SPOT" and spot_size_deg is not None:
        data.spot_size = math.radians(float(spot_size_deg))
    ob = bpy.data.objects.new(label, data)
    _link_object(ob, collection)
    ob.location = loc
    if rotation is not None:
        ob.rotation_euler = [math.radians(a) for a in _vec3(rotation, "rotation")]
    elif look_at is not None:
        ob.rotation_euler = _look_rotation(loc, _vec3(look_at, "look_at"))
    out = _object_summary(ob)
    out["light"] = {"type": kind, "energy": round(float(data.energy), 3), "color": _r(data.color)}
    return out


# ---------------------------------------------------------------------------
# Render settings, rendering, screenshots
# ---------------------------------------------------------------------------

def _resolve_engine(name):
    """Resolve an engine alias by letting Blender validate each candidate.

    Blender renamed EEVEE's identifier across releases (BLENDER_EEVEE ->
    BLENDER_EEVEE_NEXT -> BLENDER_EEVEE), and engines such as Cycles are
    registered dynamically so they do not appear in the static RNA enum_items.
    Trying the assignment against the live scene is reliable on all versions;
    the original engine is restored before returning the chosen identifier.
    """
    key = str(name).upper().strip()
    aliases = {
        "CYCLES": ("CYCLES",),
        "EEVEE": ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"),
        "EEVEE_NEXT": ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"),
        "BLENDER_EEVEE_NEXT": ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"),
        "BLENDER_EEVEE": ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"),
        "WORKBENCH": ("BLENDER_WORKBENCH",),
        "BLENDER_WORKBENCH": ("BLENDER_WORKBENCH",),
    }
    candidates = aliases.get(key, (key,))
    render = _scene().render
    original = render.engine
    for candidate in candidates:
        try:
            render.engine = candidate
        except TypeError:
            continue
        render.engine = original
        return candidate
    raise OpError(f"Unknown render engine '{name}' for this Blender version. Use 'CYCLES', 'EEVEE' or 'WORKBENCH'.")


def _set_world(scene, color=None, strength=None):
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("World")
        scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        out = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), None) or nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(bg.outputs[0], out.inputs["Surface"])
    if color is not None:
        bg.inputs["Color"].default_value = _parse_color(color)
    if strength is not None:
        bg.inputs["Strength"].default_value = float(strength)


def _render_settings(scene):
    r = scene.render
    eevee = getattr(scene, "eevee", None)
    cycles = getattr(scene, "cycles", None)
    samples = None
    if r.engine == "CYCLES" and cycles is not None:
        samples = cycles.samples
    elif eevee is not None and hasattr(eevee, "taa_render_samples"):
        samples = eevee.taa_render_samples
    world = scene.world
    world_color = world_strength = None
    if world is not None and world.use_nodes and world.node_tree is not None:
        bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
        if bg is not None:
            world_color = _r(bg.inputs["Color"].default_value)
            world_strength = round(float(bg.inputs["Strength"].default_value), 4)
    pct = int(r.resolution_percentage)
    return {
        "engine": r.engine,
        "resolution": [r.resolution_x, r.resolution_y, pct],
        "effective_resolution": [int(r.resolution_x * pct / 100), int(r.resolution_y * pct / 100)],
        "samples": samples,
        "film_transparent": bool(r.film_transparent),
        "fps": r.fps,
        "frame_range": [scene.frame_start, scene.frame_end],
        "frame_current": scene.frame_current,
        "camera": scene.camera.name if scene.camera else None,
        "output_format": r.image_settings.file_format,
        "world": world.name if world else None,
        "world_color": world_color,
        "world_strength": world_strength,
    }


@handler("set_render_settings")
def op_set_render_settings(
    engine=None, resolution_x=None, resolution_y=None, resolution_percentage=None,
    samples=None, film_transparent=None, fps=None, frame_start=None, frame_end=None,
    frame_current=None, camera=None, output_format=None, world_color=None, world_strength=None,
):
    """Update render / output settings and return the resulting configuration."""
    scene = _scene()
    r = scene.render
    if engine is not None:
        target = _resolve_engine(engine)
        try:
            r.engine = target
        except TypeError as exc:
            raise OpError(f"Could not set engine '{engine}': {exc}")
    if resolution_x is not None:
        r.resolution_x = max(1, int(resolution_x))
    if resolution_y is not None:
        r.resolution_y = max(1, int(resolution_y))
    if resolution_percentage is not None:
        r.resolution_percentage = max(1, min(1000, int(resolution_percentage)))
    if film_transparent is not None:
        r.film_transparent = bool(film_transparent)
    if fps is not None:
        r.fps = max(1, int(fps))
    if frame_start is not None:
        scene.frame_start = int(frame_start)
    if frame_end is not None:
        scene.frame_end = int(frame_end)
    if frame_current is not None:
        scene.frame_set(int(frame_current))
    if output_format is not None:
        fmt = str(output_format).upper().strip()
        if fmt not in {"PNG", "JPEG", "BMP", "TIFF", "WEBP"}:
            raise OpError("output_format must be one of PNG, JPEG, BMP, TIFF, WEBP.")
        _set_output_format(r, fmt)
    if camera is not None:
        cam = _get_object(camera)
        if cam.type != "CAMERA":
            raise OpError(f"Object '{cam.name}' is a {cam.type}, not a CAMERA.")
        scene.camera = cam
    if samples is not None:
        if r.engine == "CYCLES":
            scene.cycles.samples = max(1, int(samples))
        else:
            eevee = getattr(scene, "eevee", None)
            if eevee is not None and hasattr(eevee, "taa_render_samples"):
                eevee.taa_render_samples = max(1, int(samples))
    if world_color is not None or world_strength is not None:
        _set_world(scene, world_color, world_strength)
    return _render_settings(scene)


def _get_attr_safe(obj, name, default=None):
    """Read an RNA property that may not exist (or may raise) on every Blender version."""
    try:
        return getattr(obj, name, default)
    except Exception:  # noqa: BLE001
        return default


def _set_output_format(r, fmt):
    """Set the render output format, switching Blender 5.0+'s ``media_type`` when needed.

    Blender 5.0 split output into ``media_type`` ('IMAGE' / 'VIDEO' / 'MULTI_LAYER_IMAGE')
    and a media-specific ``file_format`` enum: 'FFMPEG' only exists while ``media_type`` is
    'VIDEO', and still formats like 'PNG' only while it is 'IMAGE'.  On 4.x and older there
    is no ``media_type`` property and the plain assignment is enough.
    """
    image_settings = r.image_settings
    media_type = _get_attr_safe(image_settings, "media_type")
    if media_type is not None:
        wanted = "VIDEO" if str(fmt).upper() == "FFMPEG" else "IMAGE"
        if media_type != wanted:
            try:
                image_settings.media_type = wanted
            except (AttributeError, TypeError, ValueError):
                pass
    image_settings.file_format = fmt


def _snapshot_render_state(scene):
    """Capture the render/frame/output settings the render tools may temporarily override."""
    r = scene.render
    cycles = getattr(scene, "cycles", None)
    eevee = getattr(scene, "eevee", None)
    ffmpeg = getattr(r, "ffmpeg", None)
    return {
        "engine": r.engine,
        "resolution_x": r.resolution_x,
        "resolution_y": r.resolution_y,
        "resolution_percentage": r.resolution_percentage,
        "film_transparent": r.film_transparent,
        "camera": scene.camera,
        "frame_current": scene.frame_current,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": r.fps,
        "fps_base": r.fps_base,
        "use_file_extension": r.use_file_extension,
        "filepath": r.filepath,
        "file_format": r.image_settings.file_format,
        "media_type": _get_attr_safe(r.image_settings, "media_type"),
        "quality": _get_attr_safe(r.image_settings, "quality", 92),
        "cycles_samples": getattr(cycles, "samples", None) if cycles is not None else None,
        "eevee_samples": getattr(eevee, "taa_render_samples", None) if eevee is not None else None,
        "ffmpeg": {
            key: _get_attr_safe(ffmpeg, key)
            for key in ("format", "codec", "constant_rate_factor", "ffmpeg_preset", "audio_codec")
        } if ffmpeg is not None else None,
    }


def _restore_render_state(scene, saved):
    """Undo the temporary overrides applied by the render tools (best effort, per field)."""
    r = scene.render
    r.engine = saved["engine"]
    r.resolution_x = saved["resolution_x"]
    r.resolution_y = saved["resolution_y"]
    r.resolution_percentage = saved["resolution_percentage"]
    r.film_transparent = saved["film_transparent"]
    scene.camera = saved["camera"]
    scene.frame_start = saved["frame_start"]
    scene.frame_end = saved["frame_end"]
    scene.frame_set(saved["frame_current"])
    r.fps = saved["fps"]
    r.fps_base = saved["fps_base"]
    r.use_file_extension = saved["use_file_extension"]
    r.filepath = saved["filepath"]
    # Restore media_type (Blender 5.0+) before file_format: the format enum depends on it.
    saved_media_type = saved.get("media_type")
    if saved_media_type is not None and _get_attr_safe(r.image_settings, "media_type") is not None:
        try:
            r.image_settings.media_type = saved_media_type
        except (AttributeError, TypeError, ValueError):
            pass
    r.image_settings.file_format = saved["file_format"]
    try:
        r.image_settings.quality = saved["quality"]
    except (AttributeError, TypeError, ValueError):
        pass
    cycles = getattr(scene, "cycles", None)
    if cycles is not None and saved["cycles_samples"] is not None:
        cycles.samples = saved["cycles_samples"]
    eevee = getattr(scene, "eevee", None)
    if eevee is not None and saved["eevee_samples"] is not None and hasattr(eevee, "taa_render_samples"):
        eevee.taa_render_samples = saved["eevee_samples"]
    ffmpeg = getattr(r, "ffmpeg", None)
    if ffmpeg is not None and saved.get("ffmpeg"):
        # Restore the container first, then the settings that depend on it.
        for key in ("format", "codec", "constant_rate_factor", "ffmpeg_preset", "audio_codec"):
            value = saved["ffmpeg"].get(key)
            if value is None:
                continue
            try:
                setattr(ffmpeg, key, value)
            except (AttributeError, TypeError, ValueError):
                pass


@handler("render_image")
def op_render_image(
    filepath=None, camera=None, resolution_x=None, resolution_y=None, engine=None,
    samples=None, frame=None, film_transparent=None, return_base64=False,
):
    """Render a still image of the current scene and return the file path.

    Resolution / engine / samples / film_transparent / camera / frame overrides apply to
    this render only: the scene's render settings are restored before returning.
    """
    scene = _scene()
    r = scene.render
    overrides = {
        "engine": engine, "resolution_x": resolution_x, "resolution_y": resolution_y,
        "samples": samples, "film_transparent": film_transparent, "camera": camera,
    }
    overrides = {k: v for k, v in overrides.items() if v is not None}
    saved = _snapshot_render_state(scene)
    try:
        if overrides:
            op_set_render_settings(**overrides)
        if frame is not None:
            scene.frame_set(int(frame))
        if scene.camera is None:
            raise OpError("No camera in the scene. Create one with create_camera, then render again.")
        path = _resolve_path(filepath, f"render_{time.strftime('%Y%m%d-%H%M%S')}.png")
        ext = os.path.splitext(path)[1].lower()
        _set_output_format(r, "JPEG" if ext in (".jpg", ".jpeg") else "PNG")
        if r.image_settings.file_format == "JPEG":
            r.image_settings.quality = 92
        r.filepath = path
        started = time.time()
        result = bpy.ops.render.render(write_still=True)
        elapsed = time.time() - started
        if "FINISHED" not in result:
            raise OpError(f"Render did not finish (operator result: {sorted(result)}).")
        if not os.path.exists(path):
            for alt in (path + ".png", path + ".jpg"):
                if os.path.exists(alt):
                    path = alt
                    break
            else:
                raise OpError(f"Render finished but no image was written at '{path}'.")
        pct = int(r.resolution_percentage)
        out = {
            "filepath": path,
            "width": int(r.resolution_x * pct / 100),
            "height": int(r.resolution_y * pct / 100),
            "engine": r.engine,
            "frame": scene.frame_current,
            "render_time_s": round(elapsed, 2),
            "size_bytes": os.path.getsize(path),
        }
        if return_base64:
            with open(path, "rb") as fh:
                out["base64"] = base64.b64encode(fh.read()).decode("ascii")
        return out
    finally:
        try:
            _restore_render_state(scene, saved)
        except Exception:  # noqa: BLE001 - never mask the render result with a restore hiccup
            pass


@handler("get_viewport_screenshot")
def op_get_viewport_screenshot(max_size=1200, filepath=None):
    """Capture the current 3D viewport as the user sees it (GUI only)."""
    if bpy.app.background:
        raise OpError(
            "Viewport screenshots need Blender's GUI (a window with a 3D Viewport). Blender is running "
            "in background mode - use render_image instead to get a picture of the scene."
        )
    wm = bpy.context.window_manager
    windows = list(wm.windows) if wm is not None else []
    win = getattr(bpy.context, "window", None) or (windows[0] if windows else None)
    area = None
    if win is not None:
        v3d = [a for a in win.screen.areas if a.type == "VIEW_3D"]
        area = v3d[0] if v3d else None
    if win is None or area is None:
        raise OpError("No 3D Viewport found. Open a 3D Viewport (or maximise one) and try again.")
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    path = _resolve_path(filepath, f"viewport_{time.strftime('%Y%m%d-%H%M%S')}.png")
    if not path.lower().endswith(".png"):
        path += ".png"
    tmp = os.path.join(tempfile.gettempdir(), f"shadevane-shot-{uuid.uuid4().hex}.png")
    saved = False
    override = {"window": win, "area": area}
    if region is not None:
        override["region"] = region
    try:
        with bpy.context.temp_override(**override):
            result = bpy.ops.screen.screenshot_area(filepath=tmp)
        saved = "FINISHED" in result and os.path.exists(tmp)
    except Exception:  # noqa: BLE001
        saved = False
    if not saved:
        try:
            with bpy.context.temp_override(window=win):
                result = bpy.ops.screen.screenshot(filepath=tmp)
            saved = "FINISHED" in result and os.path.exists(tmp)
        except Exception as exc:  # noqa: BLE001
            raise OpError(f"Could not capture the viewport: {exc}")
    if not saved:
        raise OpError("Blender did not write a screenshot (it may be busy with a modal dialog).")
    src = tmp
    try:
        if max_size and int(max_size) > 0:
            img = bpy.data.images.load(tmp, check_existing=False)
            try:
                w, h = int(img.size[0]), int(img.size[1])
                if max(w, h) > int(max_size):
                    scale = float(max_size) / float(max(w, h))
                    img.scale(max(1, int(w * scale)), max(1, int(h * scale)))
                    resized = tmp + ".resized.png"
                    img.filepath_raw = resized
                    img.file_format = "PNG"
                    img.save()
                    if os.path.exists(resized):
                        src = resized
            finally:
                bpy.data.images.remove(img)
        shutil.copyfile(src, path)
    except Exception:  # noqa: BLE001 - resizing is best effort; fall back to the raw shot
        try:
            shutil.copyfile(tmp, path)
        except OSError as exc:
            raise OpError(f"Screenshot was taken but could not be saved to '{path}': {exc}")
    finally:
        for leftover in (tmp, tmp + ".resized.png"):
            try:
                os.remove(leftover)
            except OSError:
                pass
    with open(path, "rb") as fh:
        raw = fh.read()
    width = height = None
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n":
        width = int.from_bytes(raw[16:20], "big")
        height = int.from_bytes(raw[20:24], "big")
    return {
        "filepath": path,
        "width": width,
        "height": height,
        "size_bytes": len(raw),
        "base64": base64.b64encode(raw).decode("ascii"),
    }


# ---------------------------------------------------------------------------
# Import / export / save
# ---------------------------------------------------------------------------

def _call_op(namespace, name, **kwargs):
    op = getattr(namespace, name, None)
    if op is None:
        raise OpError(f"Operator '{name}' is not available in this Blender version.")
    try:
        result = op(**kwargs)
    except RuntimeError as exc:
        raise OpError(f"Blender operator '{name}' failed: {exc}")
    if "FINISHED" not in result:
        raise OpError(f"Blender operator '{name}' did not finish (result: {sorted(result)}).")


_EXPORT_EXT = {"glb": ".glb", "gltf": ".gltf", "fbx": ".fbx", "obj": ".obj", "stl": ".stl"}


@handler("export_scene")
def op_export_scene(filepath, format=None, selected_only=False, apply_modifiers=True):
    """Export the scene (or the selected objects) to a 3D file."""
    if not filepath:
        raise OpError("'filepath' is required (relative paths go to the bridge output folder).")
    fmt = (format or os.path.splitext(str(filepath))[1].lstrip(".")).lower().strip()
    if fmt == "gltf_separate":
        fmt = "gltf"
    if fmt not in _EXPORT_EXT:
        raise OpError(f"Unsupported export format '{fmt}'. Supported: glb, gltf, fbx, obj, stl.")
    path = _resolve_path(filepath, f"scene{_EXPORT_EXT[fmt]}")
    root, ext = os.path.splitext(path)
    if ext.lower() != _EXPORT_EXT[fmt]:
        path = root + _EXPORT_EXT[fmt]
    if fmt in ("glb", "gltf"):
        _call_op(
            bpy.ops.export_scene, "gltf", filepath=path,
            export_format="GLB" if fmt == "glb" else "GLTF_SEPARATE",
            use_selection=bool(selected_only), export_apply=bool(apply_modifiers),
        )
    elif fmt == "fbx":
        _call_op(
            bpy.ops.export_scene, "fbx", filepath=path,
            use_selection=bool(selected_only), use_mesh_modifiers=bool(apply_modifiers),
        )
    elif fmt == "obj":
        if bpy.app.version >= (4, 0, 0):
            _call_op(bpy.ops.wm, "obj_export", filepath=path, export_selected_objects=bool(selected_only), apply_modifiers=bool(apply_modifiers))
        else:
            _call_op(bpy.ops.export_scene, "obj", filepath=path, use_selection=bool(selected_only), use_mesh_modifiers=bool(apply_modifiers))
    elif fmt == "stl":
        if bpy.app.version >= (4, 1, 0):
            _call_op(bpy.ops.wm, "stl_export", filepath=path, export_selected_objects=bool(selected_only), apply_modifiers=bool(apply_modifiers))
        else:
            _call_op(bpy.ops.export_mesh, "stl", filepath=path, use_selection=bool(selected_only), use_mesh_modifiers=bool(apply_modifiers))
    if not os.path.exists(path):
        raise OpError(f"Export reported success but '{path}' was not created.")
    return {"filepath": path, "format": fmt, "size_bytes": os.path.getsize(path), "selected_only": bool(selected_only)}


@handler("import_scene")
def op_import_scene(filepath, format=None):
    """Import a 3D file (glb, gltf, fbx, obj, stl) into the current scene."""
    if not filepath:
        raise OpError("'filepath' is required and must point to an existing file.")
    path = bpy.path.abspath(str(filepath))
    if not os.path.isabs(path):
        raise OpError("import_scene needs an absolute file path.")
    if not os.path.exists(path):
        raise OpError(f"File not found: {path}")
    fmt = (format or os.path.splitext(path)[1].lstrip(".")).lower()
    before = {o.name for o in bpy.data.objects}
    if fmt in ("glb", "gltf"):
        _call_op(bpy.ops.import_scene, "gltf", filepath=path)
    elif fmt == "fbx":
        _call_op(bpy.ops.import_scene, "fbx", filepath=path)
    elif fmt == "obj":
        if bpy.app.version >= (4, 0, 0):
            _call_op(bpy.ops.wm, "obj_import", filepath=path)
        else:
            _call_op(bpy.ops.import_scene, "obj", filepath=path)
    elif fmt == "stl":
        if bpy.app.version >= (4, 1, 0):
            _call_op(bpy.ops.wm, "stl_import", filepath=path)
        else:
            _call_op(bpy.ops.import_mesh, "stl", filepath=path)
    else:
        raise OpError(f"Unsupported import format '{fmt}'. Supported: glb, gltf, fbx, obj, stl.")
    new = [o.name for o in bpy.data.objects if o.name not in before]
    return {"imported": new, "count": len(new), "filepath": path}


@handler("save_blend")
def op_save_blend(filepath=None):
    """Save the current .blend (as filepath if given, else in place)."""
    if filepath:
        path = _resolve_path(filepath, "scene.blend")
        if not path.lower().endswith(".blend"):
            path += ".blend"
        _call_op(bpy.ops.wm, "save_as_mainfile", filepath=path)
    elif bpy.data.filepath:
        _call_op(bpy.ops.wm, "save_mainfile")
    else:
        raise OpError("This .blend has never been saved. Pass a 'filepath' to save it.")
    return {"filepath": bpy.data.filepath}


# ---------------------------------------------------------------------------
# Visual feedback & project safety (0.3.0)
# ---------------------------------------------------------------------------

_VIEW_DIRECTIONS = {
    "three_quarter": (1.0, -1.0, 0.6),
    "front": (0.0, -1.0, 0.25),
    "back": (0.0, 1.0, 0.25),
    "right": (1.0, 0.0, 0.25),
    "left": (-1.0, 0.0, 0.25),
    "top": (0.0, -0.35, 1.0),
    "bottom": (0.0, 0.35, -1.0),
}


def _visible_bounds():
    """Bounding box (min, max) of visible mesh objects, or None."""
    points = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.hide_render or obj.hide_viewport:
            continue
        for corner in obj.bound_box:
            points.append(obj.matrix_world @ Vector(corner))
    if not points:
        return None
    return (
        Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points))),
        Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points))),
    )


# ---------------------------------------------------------------------------
# Image compositing (0.6.0): contact sheets and before/after comparisons
# Pure bpy.data.images pixel copying - no PIL, no external tools.
# ---------------------------------------------------------------------------

_COMPOSE_BG = (0.055, 0.055, 0.06)

# 5x7 pixel font (uppercase) so composite images can carry readable labels on every platform.
_FONT_5X7 = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
}


def _peek_image_size(path):
    """Width/height of an image file via Blender's image loader."""
    if not os.path.isfile(path):
        raise OpError(f"Image file not found: {path}")
    try:
        img = bpy.data.images.load(path, check_existing=False)
    except RuntimeError as exc:
        raise OpError(f"Could not load image '{path}': {exc}")
    try:
        w, h = int(img.size[0]), int(img.size[1])
    finally:
        bpy.data.images.remove(img)
    if w <= 0 or h <= 0:
        raise OpError(f"Image '{path}' has no readable pixels.")
    return w, h


def _read_image_scaled(path, width, height):
    """Return an array('f') of RGBA pixels for ``path`` scaled to width x height."""
    if not os.path.isfile(path):
        raise OpError(f"Image file not found: {path}")
    try:
        img = bpy.data.images.load(path, check_existing=False)
    except RuntimeError as exc:
        raise OpError(f"Could not load image '{path}': {exc}")
    try:
        w, h = int(img.size[0]), int(img.size[1])
        if w <= 0 or h <= 0:
            raise OpError(f"Image '{path}' has no readable pixels.")
        if (w, h) != (width, height):
            img.scale(width, height)
        buf = array("f", [0.0]) * (width * height * 4)
        img.pixels.foreach_get(buf)
    finally:
        bpy.data.images.remove(img)
    return buf


def _save_pixels(path, width, height, buf, name="ShadevaneComposite"):
    """Write a bottom-up RGBA float buffer to a PNG file."""
    img = bpy.data.images.new(name, width=width, height=height, alpha=True)
    try:
        img.pixels.foreach_set(buf)
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise OpError(f"Composite image could not be saved to '{path}'.")


def _blit(dst, dst_w, src, src_w, src_h, x0, y0, bg=_COMPOSE_BG):
    """Copy src RGBA pixels into dst at bottom-up (x0, y0), compositing over ``bg``."""
    for y in range(src_h):
        s = y * src_w * 4
        d = ((y0 + y) * dst_w + x0) * 4
        row = src[s:s + src_w * 4]
        alphas = row[3::4]
        if min(alphas) >= 0.999:
            dst[d:d + src_w * 4] = row
            continue
        if max(alphas) <= 0.001:
            dst[d:d + src_w * 4] = array("f", bg + (1.0,)) * src_w
            continue
        for x in range(src_w):
            i = x * 4
            a = row[i + 3]
            if a >= 0.999:
                dst[d + i:d + i + 4] = row[i:i + 4]
            else:
                inv = 1.0 - a
                dst[d + i] = row[i] * a + bg[0] * inv
                dst[d + i + 1] = row[i + 1] * a + bg[1] * inv
                dst[d + i + 2] = row[i + 2] * a + bg[2] * inv
                dst[d + i + 3] = 1.0


def _blend_rect(buf, width, height, x, y_top, w, h, color):
    """Alpha-blend a rectangle (top-down coordinates) into the bottom-up buffer."""
    a = float(color[3])
    inv = 1.0 - a
    r, g, b = float(color[0]), float(color[1]), float(color[2])
    x_start, x_end = max(0, x), min(width, x + w)
    y_start, y_end = max(0, y_top), min(height, y_top + h)
    for py in range(y_start, y_end):
        row = (height - 1 - py) * width
        for px in range(x_start, x_end):
            i = (row + px) * 4
            buf[i] = r * a + buf[i] * inv
            buf[i + 1] = g * a + buf[i + 1] * inv
            buf[i + 2] = b * a + buf[i + 2] * inv
            buf[i + 3] = a + buf[i + 3] * inv


def _draw_text(buf, width, height, text, x, y_top, scale, color):
    """Draw uppercase 5x7 pixel text at (x, y_top) measured from the top-left corner."""
    cursor = x
    for ch in str(text).upper():
        glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
        for row, bits in enumerate(glyph):
            for col, bit in enumerate(bits):
                if bit != "1":
                    continue
                for dy in range(scale):
                    py = y_top + row * scale + dy
                    if py < 0 or py >= height:
                        continue
                    for dx in range(scale):
                        px = cursor + col * scale + dx
                        if px < 0 or px >= width:
                            continue
                        i = ((height - 1 - py) * width + px) * 4
                        buf[i] = color[0]
                        buf[i + 1] = color[1]
                        buf[i + 2] = color[2]
                        buf[i + 3] = color[3]
        cursor += 6 * scale


def _label_box(buf, width, height, text, x, y_top, scale=1):
    """Draw a dark backing box with light text (for labelling sheet cells)."""
    pad = 3 * scale
    box_w = len(text) * 6 * scale - scale + 2 * pad
    box_h = 7 * scale + 2 * pad
    _blend_rect(buf, width, height, x, y_top, box_w, box_h, (0.0, 0.0, 0.0, 0.62))
    _draw_text(buf, width, height, text, x + pad, y_top + pad, scale, (0.97, 0.95, 0.9, 1.0))


def _compose_contact_sheet(paths, labels, out_path, columns=3, cell_size=None, return_base64=False):
    """Composite view images into a labelled grid PNG. Returns a metadata dict."""
    count = len(paths)
    if count == 0:
        raise OpError("No images to composite.")
    cols = max(1, min(int(columns), count))
    rows = (count + cols - 1) // cols
    first_w, first_h = _peek_image_size(paths[0])
    if cell_size is not None:
        cell_w = int(cell_size)
        cell_h = max(1, int(round(cell_w * first_h / float(first_w))))
    else:
        cell_w, cell_h = first_w, first_h
    width, height = cols * cell_w, rows * cell_h
    buf = array("f", _COMPOSE_BG + (1.0,)) * (width * height)
    for index, (path, label) in enumerate(zip(paths, labels)):
        col = index % cols
        row_top = index // cols
        x0 = col * cell_w
        y0 = (rows - 1 - row_top) * cell_h
        pixels = _read_image_scaled(path, cell_w, cell_h)
        _blit(buf, width, pixels, cell_w, cell_h, x0, y0)
        if cell_w >= 72 and label:
            scale = 2 if cell_w >= 360 else 1
            text = str(label).upper()
            max_chars = max(1, (cell_w - 10) // (6 * scale))
            _label_box(buf, width, height, text[:max_chars], x0 + 4, row_top * cell_h + 4, scale)
    _save_pixels(out_path, width, height, buf, name="ShadevaneContactSheet")
    out = {
        "filepath": out_path,
        "width": width,
        "height": height,
        "columns": cols,
        "rows": rows,
        "cell_width": cell_w,
        "cell_height": cell_h,
        "count": count,
        "labels": [str(l) for l in labels],
        "size_bytes": os.path.getsize(out_path),
    }
    if return_base64:
        with open(out_path, "rb") as fh:
            out["base64"] = base64.b64encode(fh.read()).decode("ascii")
    return out


@handler("compare_renders")
def op_compare_renders(
    before, after, filepath=None, labels=None, cell_size=None, return_base64=False,
):
    """Build a labelled side-by-side before/after comparison PNG from two image files."""
    if not before or not after:
        raise OpError("'before' and 'after' image paths are required.")
    before_path = bpy.path.abspath(str(before))
    after_path = bpy.path.abspath(str(after))
    for candidate in (before_path, after_path):
        if not os.path.isfile(candidate):
            raise OpError(f"Image file not found: {candidate}")
    if labels is None:
        label_pair = ["BEFORE", "AFTER"]
    else:
        if isinstance(labels, str) or not isinstance(labels, (list, tuple)) or len(labels) != 2:
            raise OpError("'labels' must be a list of two strings, e.g. ['blocking', 'final'].")
        label_pair = [str(labels[0]), str(labels[1])]
    w1, h1 = _peek_image_size(before_path)
    _peek_image_size(after_path)
    if cell_size is not None:
        try:
            cell_w = int(cell_size)
        except (TypeError, ValueError):
            raise OpError("'cell_size' must be an integer (width of each side in pixels).")
        if cell_w < 16:
            raise OpError("'cell_size' must be at least 16 pixels.")
        cell_h = max(1, int(round(cell_w * h1 / float(w1))))
    else:
        cell_w, cell_h = w1, h1
    gap = 4
    scale = max(1, min(4, cell_h // 96))
    bar_h = 7 * scale + 12
    width = cell_w * 2 + gap
    height = bar_h + cell_h
    buf = array("f", _COMPOSE_BG + (1.0,)) * (width * height)
    _blend_rect(buf, width, height, 0, 0, width, bar_h, (0.11, 0.11, 0.12, 1.0))
    for idx, (path, label) in enumerate(((before_path, label_pair[0]), (after_path, label_pair[1]))):
        x0 = idx * (cell_w + gap)
        pixels = _read_image_scaled(path, cell_w, cell_h)
        _blit(buf, width, pixels, cell_w, cell_h, x0, 0)
        text = str(label).upper() or ("BEFORE" if idx == 0 else "AFTER")
        max_chars = max(1, (cell_w - 12) // (6 * scale))
        color = (0.96, 0.94, 0.9, 1.0) if idx == 0 else (1.0, 0.62, 0.33, 1.0)
        _draw_text(buf, width, height, text[:max_chars], x0 + 6, (bar_h - 7 * scale) // 2, scale, color)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = _resolve_path(filepath, f"compare_{stamp}.png")
    if os.path.isdir(out_path):
        out_path = os.path.join(out_path, f"compare_{stamp}.png")
    elif not out_path.lower().endswith(".png"):
        out_path = os.path.splitext(out_path)[0] + ".png"
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    _save_pixels(out_path, width, height, buf, name="ShadevaneCompare")
    out = {
        "filepath": out_path,
        "width": width,
        "height": height,
        "before": before_path,
        "after": after_path,
        "labels": label_pair,
        "cell_width": cell_w,
        "cell_height": cell_h,
        "label_bar_height": bar_h,
        "gap": gap,
        "size_bytes": os.path.getsize(out_path),
    }
    if return_base64:
        with open(out_path, "rb") as fh:
            out["base64"] = base64.b64encode(fh.read()).decode("ascii")
    return out


@handler("render_multiview")
def op_render_multiview(
    views=None, target=None, distance=None, name_prefix="inspect",
    filepath=None, resolution_x=640, resolution_y=400, samples=24,
    engine=None, return_base64=False, layout="separate", columns=3, cell_size=None,
):
    """Render several angles of the scene in one call for visual inspection.

    ``layout="separate"`` (default) returns one image per view; ``layout="sheet"`` also
    composites the views into a labelled contact-sheet PNG and returns a single image.
    """
    scene = _scene()
    selected = list(views) if views else ["three_quarter", "front", "top"]
    if not selected:
        raise OpError("'views' must contain at least one angle.")
    unknown = [v for v in selected if v not in _VIEW_DIRECTIONS]
    if unknown:
        raise OpError(
            f"Unknown view(s): {', '.join(unknown)}. "
            f"Choose from: {', '.join(_VIEW_DIRECTIONS)}."
        )
    layout_name = str(layout or "separate").lower().strip()
    if layout_name not in ("separate", "sheet"):
        raise OpError("'layout' must be 'separate' or 'sheet'.")
    try:
        cols = int(columns)
    except (TypeError, ValueError):
        raise OpError("'columns' must be an integer.")
    if cols < 1:
        raise OpError("'columns' must be at least 1.")
    if cell_size is not None:
        try:
            cell_size = int(cell_size)
        except (TypeError, ValueError):
            raise OpError("'cell_size' must be an integer (cell width in pixels).")
        if cell_size < 16:
            raise OpError("'cell_size' must be at least 16 pixels.")
    bounds = _visible_bounds()
    if target is not None:
        if not isinstance(target, (list, tuple)) or len(target) != 3:
            raise OpError("'target' must be [x, y, z].")
        aim = Vector(float(v) for v in target)
    elif bounds is not None:
        aim = (bounds[0] + bounds[1]) * 0.5
    else:
        aim = Vector((0.0, 0.0, 0.0))
    if distance is None:
        diag = (bounds[1] - bounds[0]).length if bounds is not None else 2.0
        dist = max(2.0, diag * 1.4)
    else:
        dist = float(distance)
        if dist <= 0:
            raise OpError("'distance' must be positive.")

    # Base path: filepath can be a directory or a filename stem.
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = _resolve_path(filepath, os.path.join(_output_dir(), f"{name_prefix}_{stamp}"))
    if os.path.isdir(base):
        prefix, out_dir = name_prefix, base
    else:
        if base.lower().endswith((".png", ".jpg", ".jpeg")):
            base = os.path.splitext(base)[0]
        prefix = os.path.basename(base) or name_prefix
        out_dir = os.path.dirname(base) or _output_dir()
    os.makedirs(out_dir, exist_ok=True)

    # Temporary inspection camera; restore everything afterwards.
    cam_data = bpy.data.cameras.new("ShadevaneInspectCam")
    cam_data.lens = 45
    cam = bpy.data.objects.new("ShadevaneInspectCam", cam_data)
    scene.collection.objects.link(cam)
    r = scene.render
    saved = {
        "camera": scene.camera,
        "filepath": r.filepath,
        "file_format": r.image_settings.file_format,
        "media_type": _get_attr_safe(r.image_settings, "media_type"),
        "engine": r.engine,
        "resolution_x": r.resolution_x,
        "resolution_y": r.resolution_y,
        "resolution_percentage": r.resolution_percentage,
        "samples": getattr(scene.cycles, "samples", None) if hasattr(scene, "cycles") else None,
        "eevee_samples": getattr(getattr(scene, "eevee", None), "taa_render_samples", None),
    }
    scene.camera = cam
    rendered = []
    want_view_b64 = bool(return_base64) and layout_name == "separate"
    try:
        for view in selected:
            direction = Vector(_VIEW_DIRECTIONS[view]).normalized()
            cam.location = aim + direction * dist
            cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
            path = os.path.join(out_dir, f"{prefix}_{view}.png")
            info = op_render_image(
                filepath=path, resolution_x=resolution_x, resolution_y=resolution_y,
                samples=samples, engine=engine, return_base64=want_view_b64,
            )
            info["view"] = view
            rendered.append(info)
        result = {
            "target": [round(float(v), 4) for v in aim],
            "distance": round(dist, 4),
            "views": rendered,
            "count": len(rendered),
            "layout": layout_name,
            "camera_restored": True,
        }
        if layout_name == "sheet":
            sheet_path = os.path.join(out_dir, f"{prefix}_sheet.png")
            sheet = _compose_contact_sheet(
                [item["filepath"] for item in rendered],
                [item["view"] for item in rendered],
                sheet_path, columns=cols, cell_size=cell_size,
                return_base64=bool(return_base64),
            )
            b64 = sheet.pop("base64", None)
            result["sheet"] = sheet
            result["columns"] = sheet["columns"]
            result["rows"] = sheet["rows"]
            if b64:
                result["base64"] = b64  # one image block for the whole sheet
        return result
    finally:
        scene.camera = saved["camera"]
        r.filepath = saved["filepath"]
        if saved.get("media_type") is not None and _get_attr_safe(r.image_settings, "media_type") is not None:
            try:
                r.image_settings.media_type = saved["media_type"]
            except (AttributeError, TypeError, ValueError):
                pass
        r.image_settings.file_format = saved["file_format"]
        r.engine = saved["engine"]
        r.resolution_x = saved["resolution_x"]
        r.resolution_y = saved["resolution_y"]
        r.resolution_percentage = saved["resolution_percentage"]
        if saved["samples"] is not None and hasattr(scene, "cycles"):
            scene.cycles.samples = saved["samples"]
        eevee = getattr(scene, "eevee", None)
        if saved["eevee_samples"] is not None and eevee is not None and hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = saved["eevee_samples"]
        bpy.data.objects.remove(cam, do_unlink=True)
        bpy.data.cameras.remove(cam_data, do_unlink=True)


_VIDEO_EXTENSIONS = (".mp4", ".mkv", ".mov", ".webm", ".avi")


def _find_video_output(path):
    """Return the video file Blender wrote for an FFmpeg animation render."""
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    stem = os.path.splitext(path)[0]
    for ext in _VIDEO_EXTENSIONS:
        cand = stem + ext
        if os.path.isfile(cand) and os.path.getsize(cand) > 0:
            return cand
    parent = os.path.dirname(path) or "."
    base = os.path.basename(stem)
    try:
        matches = [
            os.path.join(parent, entry) for entry in os.listdir(parent)
            if entry.startswith(base) and os.path.splitext(entry)[1].lower() in _VIDEO_EXTENSIONS
        ]
    except OSError:
        matches = []
    if matches:
        matches.sort(key=os.path.getmtime, reverse=True)
        return matches[0]
    return None


@handler("render_turntable")
def op_render_turntable(
    frames=24, fps=24, angle=360.0, elevation=20.0, target=None, distance=None,
    filepath=None, name_prefix="turntable", resolution_x=640, resolution_y=400,
    samples=24, engine=None, return_base64=False,
):
    """Render an orbiting camera move around the subject and encode it as an MP4 video.

    Uses Blender's built-in FFmpeg output (no external tools). A temporary orbit rig
    (pivot empty + camera) is created, keyframed linearly for a seamless loop, and removed
    afterwards; the original camera and render settings are restored before returning.
    """
    scene = _scene()
    r = scene.render
    try:
        total = int(frames)
        fps_int = int(fps)
    except (TypeError, ValueError):
        raise OpError("'frames' and 'fps' must be integers.")
    if not 1 <= total <= 1000:
        raise OpError("'frames' must be between 1 and 1000.")
    if not 1 <= fps_int <= 120:
        raise OpError("'fps' must be between 1 and 120.")
    try:
        angle_deg = float(angle)
        elevation_deg = float(elevation)
    except (TypeError, ValueError):
        raise OpError("'angle' and 'elevation' must be numbers.")
    if not math.isfinite(angle_deg) or abs(angle_deg) < 1e-6:
        raise OpError("'angle' must be a non-zero number of degrees (use 360 for a full loop).")
    if not math.isfinite(elevation_deg) or not -89.0 <= elevation_deg <= 89.0:
        raise OpError("'elevation' must be between -89 and 89 degrees.")

    bounds = _visible_bounds()
    if target is not None:
        if not isinstance(target, (list, tuple)) or len(target) != 3:
            raise OpError("'target' must be [x, y, z].")
        aim = Vector(float(v) for v in target)
    elif bounds is not None:
        aim = (bounds[0] + bounds[1]) * 0.5
    else:
        aim = Vector((0.0, 0.0, 0.0))
    if distance is None:
        diag = (bounds[1] - bounds[0]).length if bounds is not None else 2.0
        dist = max(2.0, diag * 1.4)
    else:
        dist = float(distance)
        if dist <= 0:
            raise OpError("'distance' must be positive.")

    # Output path: always an .mp4 (Blender appends the container extension).
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = _resolve_path(filepath, os.path.join(_output_dir(), f"{name_prefix}_{stamp}.mp4"))
    if os.path.isdir(base):
        out_dir = base
        out_path = os.path.join(out_dir, f"{name_prefix}_{stamp}.mp4")
    else:
        out_dir = os.path.dirname(base) or _output_dir()
        out_path = os.path.splitext(base)[0] + ".mp4"
    os.makedirs(out_dir, exist_ok=True)

    elev = math.radians(elevation_deg)
    horizontal = dist * math.cos(elev)
    height = dist * math.sin(elev)

    saved = _snapshot_render_state(scene)
    pivot = cam = cam_data = None
    try:
        if engine is not None:
            op_set_render_settings(engine=engine)
        r.resolution_x = max(1, int(resolution_x))
        r.resolution_y = max(1, int(resolution_y))
        if r.engine == "CYCLES":
            scene.cycles.samples = max(1, int(samples))
        else:
            eevee = getattr(scene, "eevee", None)
            if eevee is not None and hasattr(eevee, "taa_render_samples"):
                eevee.taa_render_samples = max(1, int(samples))
        r.fps = fps_int
        r.fps_base = 1.0
        r.film_transparent = False  # video has no alpha channel
        scene.frame_start = 1
        scene.frame_end = total

        # Orbit rig: pivot at the target rotates; the camera is parented at a fixed offset
        # and aimed at the pivot, so one linear Z rotation sweeps the whole camera arc.
        pivot = bpy.data.objects.new("ShadevaneTurntablePivot", None)
        scene.collection.objects.link(pivot)
        pivot.location = aim
        pivot.rotation_euler = (0.0, 0.0, 0.0)
        pivot.keyframe_insert(data_path="rotation_euler", frame=1)
        pivot.rotation_euler = (0.0, 0.0, math.radians(angle_deg))
        pivot.keyframe_insert(data_path="rotation_euler", frame=total + 1)
        _set_keyframe_interpolation(pivot, "rotation_euler", 1, "LINEAR")
        _set_keyframe_interpolation(pivot, "rotation_euler", total + 1, "LINEAR")

        cam_data = bpy.data.cameras.new("ShadevaneTurntableCam")
        cam_data.lens = 45
        cam = bpy.data.objects.new("ShadevaneTurntableCam", cam_data)
        scene.collection.objects.link(cam)
        cam.parent = pivot
        cam.location = (horizontal, 0.0, height)
        cam.rotation_euler = (Vector((0.0, 0.0, 0.0)) - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam
        scene.frame_set(1)

        # Encode with Blender's built-in FFmpeg (MPEG-4 / H.264).
        # Assign the full .mp4 path: a bare stem makes Blender append a "0001-0024" frame suffix.
        r.filepath = out_path
        r.use_file_extension = True
        _set_output_format(r, "FFMPEG")
        ffmpeg = getattr(r, "ffmpeg", None)
        if ffmpeg is not None:
            for key, value in (
                ("format", "MPEG4"), ("codec", "H264"),
                ("constant_rate_factor", "HIGH"), ("audio_codec", "NONE"),
            ):
                try:
                    setattr(ffmpeg, key, value)
                except (AttributeError, TypeError, ValueError):
                    pass

        started = time.time()
        result = bpy.ops.render.render(animation=True)
        elapsed = time.time() - started
        if "FINISHED" not in result:
            raise OpError(f"Turntable render did not finish (operator result: {sorted(result)}).")
        written = _find_video_output(out_path)
        if not written:
            raise OpError(f"Turntable render finished but no video file was written near '{out_path}'.")
        pct = int(r.resolution_percentage)
        out = {
            "filepath": written,
            "frames": total,
            "fps": fps_int,
            "duration_s": round(total / float(fps_int), 2),
            "angle_deg": round(angle_deg, 2),
            "elevation_deg": round(elevation_deg, 2),
            "width": int(r.resolution_x * pct / 100),
            "height": int(r.resolution_y * pct / 100),
            "engine": r.engine,
            "samples": _render_settings(scene).get("samples"),
            "target": _r(aim),
            "distance": round(dist, 4),
            "render_time_s": round(elapsed, 2),
            "size_bytes": os.path.getsize(written),
            "camera_restored": True,
        }
        if return_base64:
            mid = max(1, (total + 1) // 2)
            poster_path = os.path.join(
                out_dir, f"{os.path.splitext(os.path.basename(written))[0]}_poster.png"
            )
            poster = op_render_image(filepath=poster_path, frame=mid, return_base64=True)
            b64 = poster.pop("base64", None)
            out["poster"] = poster
            if b64:
                out["base64"] = b64
        return out
    finally:
        try:
            if cam is not None:
                bpy.data.objects.remove(cam, do_unlink=True)
            if pivot is not None:
                anim = getattr(pivot, "animation_data", None)
                action = getattr(anim, "action", None) if anim is not None else None
                bpy.data.objects.remove(pivot, do_unlink=True)
                if action is not None and action.users == 0:
                    try:
                        bpy.data.actions.remove(action)
                    except Exception:  # noqa: BLE001
                        pass
            if cam_data is not None:
                bpy.data.cameras.remove(cam_data, do_unlink=True)
        finally:
            try:
                _restore_render_state(scene, saved)
            except Exception:  # noqa: BLE001 - never mask the render result with a restore hiccup
                pass


# ---------------------------------------------------------------------------
# Checkpoints: snapshot copies, auto-checkpoints, in-session rollback
# ---------------------------------------------------------------------------

# scatter_objects saves an automatic checkpoint from this many objects upwards.
_LARGE_SCATTER_AUTO_CHECKPOINT = 20


def _save_checkpoint_copy(label=None, filepath=None, auto=False, reason=None):
    """Write a .blend snapshot copy of the open scene and record it in the session list."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = str(label).strip() if label else f"checkpoint_{stamp}"
    path = _resolve_path(filepath, f"{name}.blend")
    if not path.lower().endswith(".blend"):
        path += ".blend"
    _call_op(bpy.ops.wm, "save_as_mainfile", filepath=path, copy=True)
    if not os.path.exists(path):
        raise OpError(f"Checkpoint did not write a file at '{path}'.")
    entry = {
        "name": name,
        "filepath": path,
        "size_bytes": os.path.getsize(path),
        "created_at": time.time(),
        "current_file": bpy.data.filepath or None,
        "auto": bool(auto),
    }
    if reason:
        entry["reason"] = reason
    bridge._state.checkpoints.appendleft(entry)
    return entry


def _auto_checkpoint_enabled(requested=False):
    if requested:
        return True
    try:
        prefs = get_prefs()
        return bool(prefs is not None and prefs.auto_checkpoint)
    except Exception:  # noqa: BLE001
        return False


def _maybe_auto_checkpoint(prefix, requested, reason):
    """Save a safety copy before a destructive edit when enabled.

    Raises OpError when the copy cannot be written so the destructive edit is
    refused instead of silently losing work.
    """
    if not _auto_checkpoint_enabled(requested):
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        entry = _save_checkpoint_copy(f"{prefix}_{stamp}", None, auto=True, reason=reason)
    except Exception as exc:  # noqa: BLE001
        raise OpError(f"Auto-checkpoint before {reason} failed, so nothing was changed: {exc}")
    entry["note"] = (
        "Automatic safety copy saved before a destructive edit; "
        "roll back with restore_checkpoint(name=...)."
    )
    return entry


@handler("create_checkpoint")
def op_create_checkpoint(name=None, filepath=None):
    """Save a safe .blend snapshot copy without changing the open file."""
    entry = _save_checkpoint_copy(name, filepath)
    entry["note"] = (
        "Snapshot saved as a copy; the open scene is unchanged. "
        "Roll back in-session with restore_checkpoint(name=...), or open this .blend file in Blender."
    )
    return entry


@handler("list_checkpoints")
def op_list_checkpoints(limit=20):
    """List checkpoints created in this bridge session."""
    items = list(bridge._state.checkpoints)[: max(1, min(int(limit), 100))]
    out = []
    for item in items:
        copy = dict(item)
        copy["exists"] = os.path.exists(item["filepath"])
        copy["size_bytes"] = os.path.getsize(item["filepath"]) if copy["exists"] else 0
        out.append(copy)
    return {"count": len(out), "checkpoints": out}


@handler("restore_checkpoint")
def op_restore_checkpoint(name=None, filepath=None, safety_copy=True):
    """Reopen a checkpoint .blend in this session after the RPC reply is sent."""
    if bridge._state.pending_open is not None:
        raise OpError("Another checkpoint restore is already pending; call ping first.")
    entry = None
    if filepath:
        raw_path = bpy.path.abspath(str(filepath).strip())
        if not os.path.isabs(raw_path):
            raw_path = os.path.join(_output_dir(), raw_path)
        raw_path = os.path.normpath(raw_path)
    else:
        key = str(name).strip() if name else ""
        available = [e["name"] for e in bridge._state.checkpoints]
        if not key:
            raise OpError(
                "Provide 'name' (from list_checkpoints) or 'filepath'. "
                + (f"Available checkpoints: {', '.join(available)}." if available
                   else "No checkpoints in this session yet; call create_checkpoint first.")
            )
        for item in bridge._state.checkpoints:
            base = os.path.splitext(os.path.basename(item.get("filepath", "")))[0]
            if item.get("name") == key or base == key:
                entry = item
                break
        if entry is None:
            raise OpError(
                f"No checkpoint named '{key}' in this session. "
                + (f"Available checkpoints: {', '.join(available)}." if available
                   else "Call create_checkpoint first.")
            )
        raw_path = entry["filepath"]
    if not raw_path.lower().endswith(".blend"):
        raise OpError(f"restore_checkpoint only opens .blend files, got '{raw_path}'.")
    if not os.path.isfile(raw_path):
        raise OpError(f"Checkpoint file not found on disk: '{raw_path}'.")
    previous_file = bpy.data.filepath or None
    safety = None
    if safety_copy:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            safety = _save_checkpoint_copy(f"pre_restore_{stamp}", None, auto=True, reason="before_restore")
        except Exception as exc:  # noqa: BLE001
            raise OpError(f"Could not save a safety copy of the current scene, so restore was cancelled: {exc}")
        safety["note"] = "Automatic safety copy saved before restore_checkpoint; restore it to undo the rollback."
    if not bridge.schedule_open_mainfile(
        raw_path,
        previous_file=previous_file,
        safety_copy=safety["filepath"] if safety else None,
    ):
        raise OpError("Another checkpoint restore is already pending; call ping first.")
    return {
        "scheduled": True,
        "filepath": raw_path,
        "checkpoint": entry["name"] if entry is not None else os.path.splitext(os.path.basename(raw_path))[0],
        "previous_file": previous_file,
        "safety_copy": (
            {"name": safety["name"], "filepath": safety["filepath"], "size_bytes": safety["size_bytes"]}
            if safety else None
        ),
        "note": (
            "The checkpoint opens on the next bridge tick, after this reply is delivered. "
            "Call ping or get_scene_info to confirm the restored scene (ping.last_restore.ok)."
        ),
    }


@handler("get_request_history")
def op_get_request_history(limit=25):
    """Return recent mutating requests for auditing and checkpoint planning."""
    items = list(bridge._state.request_history)[: max(1, min(int(limit), 100))]
    return {
        "count": len(items),
        "total_served": bridge._state.requests_served,
        "history": items,
    }


@handler("get_request_status")
def op_get_request_status(request_id=None):
    """Return the status and result summary of a tracked request_id."""
    if request_id is None or not str(request_id).strip():
        raise OpError("Provide 'request_id' (from a mutating tool call or get_request_history).")
    rec = bridge.get_request_record(request_id)
    if rec is None:
        raise OpError(
            f"Unknown request_id '{str(request_id).strip()}'. Up to "
            f"{bridge.MAX_TRACKED_REQUESTS} recent ids are tracked per bridge session; "
            "see get_request_history for recorded mutating calls."
        )
    return rec


# ---------------------------------------------------------------------------
# High-leverage quality tools (0.4.0)
# ---------------------------------------------------------------------------

def _world_bounds(ob):
    """World-space (min, max) Vector pair for an object's local bounding box."""
    corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return (
        Vector((min(p.x for p in corners), min(p.y for p in corners), min(p.z for p in corners))),
        Vector((max(p.x for p in corners), max(p.y for p in corners), max(p.z for p in corners))),
    )


def _is_large_surface(bmin, bmax, threshold=8.0):
    """True for floors / roads / ceilings whose XY footprint dominates the scene."""
    return (bmax.x - bmin.x) * (bmax.y - bmin.y) >= threshold


@handler("validate_scene")
def op_validate_scene(max_objects=300, ground_tolerance=0.05, intersection_tolerance=0.02,
                      include_bounds=False):
    """Audit visible meshes for floating objects, intersections, missing materials and debris."""
    max_objects = max(1, min(int(max_objects), 1000))
    gtol = max(0.0, float(ground_tolerance))
    itol = max(0.001, float(intersection_tolerance))
    objs = [o for o in _scene().objects if o.type == "MESH" and not o.hide_render and o.data is not None][:max_objects]
    bounds = {}
    for ob in objs:
        try:
            bounds[ob.name] = _world_bounds(ob)
        except Exception:  # noqa: BLE001
            continue
    if not bounds:
        return {
            "checked_objects": 0, "ground_z": None, "issue_count": 0,
            "summary": {"floating": 0, "intersections": 0, "missing_material": 0,
                        "degenerate_scale": 0, "temp_object": 0},
            "issues": [], "ok_to_render": True,
        }
    ground_z = min(b[0].z for b in bounds.values())
    issues = []
    counts = {"floating": 0, "intersections": 0, "missing_material": 0,
              "degenerate_scale": 0, "temp_object": 0}

    # 1. Floating objects: bottom clearly above ground/support with nothing underneath.
    for ob in objs:
        pair = bounds.get(ob.name)
        if pair is None:
            continue
        bmin, bmax = pair
        footprint = (bmax.x - bmin.x) * (bmax.y - bmin.y)
        if _is_large_surface(bmin, bmax) or footprint > 6.0:
            continue
        bottom = bmin.z
        if bottom <= ground_z + gtol or bottom > ground_z + 4.0:
            continue
        supported = False
        best_top = ground_z
        for other in objs:
            if other.name == ob.name:
                continue
            omin, omax = bounds.get(other.name, (None, None))
            if omin is None:
                continue
            # XY overlap with candidate support?
            if min(bmax.x, omax.x) - max(bmin.x, omin.x) <= 0:
                continue
            if min(bmax.y, omax.y) - max(bmin.y, omin.y) <= 0:
                continue
            if omax.z <= bottom + gtol and omax.z >= best_top:
                best_top = omax.z
            if omin.z - gtol <= bottom <= omax.z + gtol:
                supported = True
                break
        if not supported and bottom - best_top > gtol:
            counts["floating"] += 1
            issues.append({
                "type": "floating", "object": ob.name, "severity": "warning",
                "bottom_z": round(float(bottom), 4), "support_z": round(float(best_top), 4),
                "gap": round(float(bottom - best_top), 4),
                "hint": f"Lower '{ob.name}' by {round(bottom - best_top, 4)} m or add a supporting surface.",
            })

    # 2. Significant AABB intersections between non-shell objects.
    names = [o.name for o in objs if o.name in bounds]
    for i, na in enumerate(names):
        amin, amax = bounds[na]
        large_a = _is_large_surface(amin, amax)
        avol = max(1e-9, (amax.x - amin.x) * (amax.y - amin.y) * (amax.z - amin.z))
        for nb in names[i + 1:]:
            bmin, bmax = bounds[nb]
            if large_a and _is_large_surface(bmin, bmax):
                continue
            ox = min(amax.x, bmax.x) - max(amin.x, bmin.x)
            oy = min(amax.y, bmax.y) - max(amin.y, bmin.y)
            oz = min(amax.z, bmax.z) - max(amin.z, bmin.z)
            if ox <= itol or oy <= itol or oz <= itol:
                continue
            bvol = max(1e-9, (bmax.x - bmin.x) * (bmax.y - bmin.y) * (bmax.z - bmin.z))
            overlap = ox * oy * oz
            pct = overlap / min(avol, bvol) * 100.0
            if pct < 5.0:
                continue
            counts["intersections"] += 1
            issues.append({
                "type": "intersections", "objects": [na, nb], "severity": "warning",
                "overlap_pct": round(float(min(pct, 100.0)), 1),
                "hint": f"'{na}' and '{nb}' bounding boxes overlap by {round(min(pct, 100.0), 1)}%; "
                        "check for clipping (e.g. sheets through blankets, props through walls).",
            })

    # 3. Missing materials, degenerate scale, leftover temp objects.
    temp_tokens = ("shadevaneinspect", "tmp", "temp", "_debug")
    for ob in objs:
        if ob.name in bounds and not ob.material_slots:
            counts["missing_material"] += 1
            issues.append({"type": "missing_material", "object": ob.name, "severity": "info",
                           "hint": f"Assign a material to '{ob.name}' or give it a named placeholder."})
        if any(abs(float(v)) < 1e-4 for v in ob.scale):
            counts["degenerate_scale"] += 1
            issues.append({"type": "degenerate_scale", "object": ob.name, "severity": "warning",
                           "hint": f"'{ob.name}' has a near-zero scale axis; reset it to avoid render artefacts."})
        low = ob.name.lower()
        if any(tok in low for tok in temp_tokens):
            counts["temp_object"] += 1
            issues.append({"type": "temp_object", "object": ob.name, "severity": "info",
                           "hint": f"'{ob.name}' looks like a temporary/debug object; delete before delivery."})

    issues = issues[:60]
    out = {
        "checked_objects": len(objs),
        "ground_z": round(float(ground_z), 4),
        "issue_count": len(issues),
        "summary": counts,
        "issues": issues,
        "ok_to_render": counts["floating"] == 0 and counts["intersections"] == 0 and counts["degenerate_scale"] == 0,
        "hint": "Bounding-box checks are approximate; confirm findings with render_multiview(include_image=true).",
    }
    if include_bounds:
        out["bounds"] = {name: [_r(b[0]), _r(b[1])] for name, b in bounds.items()}
    return out


@handler("scatter_objects")
def op_scatter_objects(
    source, count=10, seed=42, area=None, surface=None, min_distance=0.0, z_offset=0.0,
    rotation_jitter=15.0, scale_min=0.85, scale_max=1.15, name_prefix=None,
    collection=None, material=None, instance=True, auto_checkpoint=False,
):
    """Seeded procedural scatter with surface snapping, spacing and linked instances."""
    count = max(1, min(int(count), 300))
    rng = random.Random(seed)
    if area is None:
        xmin, xmax, ymin, ymax = -5.0, 5.0, -5.0, 5.0
    elif isinstance(area, dict):
        xr = area.get("x", [-5.0, 5.0])
        yr = area.get("y", [-5.0, 5.0])
        xmin, xmax = float(xr[0]), float(xr[1])
        ymin, ymax = float(yr[0]), float(yr[1])
    elif isinstance(area, (list, tuple)) and len(area) == 4:
        xmin, xmax, ymin, ymax = [float(v) for v in area]
    else:
        raise OpError("'area' must be [xmin, xmax, ymin, ymax] or {'x': [..], 'y': [..]}.")
    if xmax <= xmin or ymax <= ymin:
        raise OpError("'area' must have max > min on both X and Y.")
    smin, smax = float(scale_min), float(scale_max)
    if smin <= 0 or smax < smin:
        raise OpError("'scale_min'/'scale_max' must satisfy 0 < scale_min <= scale_max.")
    rj = max(0.0, float(rotation_jitter))
    md = max(0.0, float(min_distance))

    # Template: either an existing object or a primitive kind to create once.
    src = str(source).strip()
    template = bpy.data.objects.get(src)
    if template is None and src.lower() not in _PRIMITIVE_OPS:
        raise OpError(f"Source '{source}' is neither an existing object nor a primitive type "
                      f"({', '.join(sorted(_PRIMITIVE_OPS))}).")
    checkpoint = None
    if count >= _LARGE_SCATTER_AUTO_CHECKPOINT:
        checkpoint = _maybe_auto_checkpoint("before_scatter", auto_checkpoint, "scatter_objects")
    created_template = False
    if template is None:
        kind = src.lower()
        _ensure_object_mode()
        before = {o.name for o in bpy.data.objects}
        getattr(bpy.ops.mesh, _PRIMITIVE_OPS[kind][0])()
        fresh = [o for o in bpy.data.objects if o.name not in before]
        if not fresh:
            raise OpError("Could not create the scatter template primitive.")
        template = fresh[0]
        created_template = True
        if material is not None:
            _apply_material_spec(template, material)
        if collection:
            _move_to_collection(template, collection)
    elif material is not None:
        # Don't mutate the user's source object's material; clone its data first.
        if template.data is not None and hasattr(template.data, "copy"):
            template = template.copy()
            template.data = template.data.copy()
            template.name = f"_{template.name}_scatter_src"
            _scene().collection.objects.link(template)
            created_template = True
            _apply_material_spec(template, material)
            if collection:
                _move_to_collection(template, collection)

    template_mesh = template.data
    if template.type != "MESH" or template_mesh is None:
        raise OpError(f"Scatter source '{source}' must be a MESH object.")

    # Optional raycast surface in world space (BVHTree.FromObject is local-space).
    bvh = None
    surface_inv = None
    surface_mat = None
    surface_obj = None
    surface_top = 0.0
    if surface:
        surface_obj = _get_object(surface)
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            from mathutils.bvhtree import BVHTree
            bvh = BVHTree.FromObject(surface_obj, depsgraph)
            surface_inv = surface_obj.matrix_world.inverted()
            surface_mat = surface_obj.matrix_world
            surface_top = _world_bounds(surface_obj)[1].z
        except Exception as exc:  # noqa: BLE001
            raise OpError(f"Cannot raycast onto surface '{surface}': {exc}")

    prefix = name_prefix or f"{source}_"
    placed = []
    positions = []
    attempts = 0
    max_attempts = count * 40
    while len(placed) < count and attempts < max_attempts:
        attempts += 1
        x = rng.uniform(xmin, xmax)
        y = rng.uniform(ymin, ymax)
        if md > 0 and any((x - px) ** 2 + (y - py) ** 2 < md * md for px, py, _ in positions):
            continue
        z = float(z_offset)
        if bvh is not None:
            origin_local = surface_inv @ Vector((x, y, surface_top + 100.0))
            dir_local = (surface_inv.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            hit = bvh.ray_cast(origin_local, dir_local, 500.0)
            if hit[0] is None:
                continue
            z = float((surface_mat @ hit[0]).z) + float(z_offset)
        ob = bpy.data.objects.new(f"{prefix}{len(placed) + 1:03d}",
                                  template_mesh if instance else template_mesh.copy())
        _scene().collection.objects.link(ob)
        ob.location = (x, y, z)
        sc = rng.uniform(smin, smax)
        ob.scale = (sc, sc, sc)
        ob.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(-rj, rj)))
        if collection:
            _move_to_collection(ob, collection)
        placed.append(ob.name)
        positions.append((x, y, z))

    if created_template:
        bpy.data.objects.remove(template, do_unlink=True)
    _update_view()
    out = {
        "count": len(placed),
        "requested": count,
        "seed": seed,
        "source": src,
        "surface": surface_obj.name if surface_obj else None,
        "instances": bool(instance),
        "min_distance": md,
        "objects": placed,
        "positions": [[round(v, 4) for v in p] for p in positions[:50]],
        "note": "Linked instances share mesh data; edit the source mesh to change all copies." if instance else None,
    }
    if checkpoint:
        out["auto_checkpoint"] = checkpoint
    return out


_ATMOSPHERE_PRESETS = {
    "dusk": {
        "world_color": "#26324a", "world_strength": 0.35,
        "sun_color": "#ffb27a", "sun_energy": 1.2, "sun_rotation": [12, 0, 35],
        "fog_color": "#35445f", "fog_density": 0.012, "exposure": 0.0,
    },
    "overcast": {
        "world_color": "#8e9aa6", "world_strength": 0.65,
        "sun_color": "#dfe6ee", "sun_energy": 1.5, "sun_rotation": [50, 0, 20],
        "fog_color": "#9aa6b2", "fog_density": 0.004, "exposure": 0.0,
    },
    "daylight": {
        "world_color": "#9ec5e8", "world_strength": 0.8,
        "sun_color": "#fff2d6", "sun_energy": 3.2, "sun_rotation": [35, 0, -30],
        "fog_color": "#b9d2e8", "fog_density": 0.002, "exposure": -0.2,
    },
    "golden_hour": {
        "world_color": "#d99a66", "world_strength": 0.5,
        "sun_color": "#ffb463", "sun_energy": 3.0, "sun_rotation": [10, 0, 60],
        "fog_color": "#d9a778", "fog_density": 0.008, "exposure": -0.1,
    },
    "neon_night": {
        "world_color": "#0c1024", "world_strength": 0.15,
        "sun_color": "#3f5cff", "sun_energy": 0.5, "sun_rotation": [25, 0, 80],
        "fog_color": "#131a38", "fog_density": 0.018, "exposure": 0.3,
    },
    "abandoned": {
        "world_color": "#3a4450", "world_strength": 0.25,
        "sun_color": "#c9d3dd", "sun_energy": 1.4, "sun_rotation": [18, 0, 40],
        "fog_color": "#4a5560", "fog_density": 0.015, "exposure": -0.3,
    },
}


@handler("set_atmosphere")
def op_set_atmosphere(preset="dusk", world_color=None, world_strength=None,
                      sun_energy=None, sun_color=None, sun_rotation=None,
                      fog_density=None, fog_color=None, exposure=None,
                      create_sun=True, create_fog=True):
    """Apply a named mood preset (world, sun, haze, exposure) in one call."""
    key = str(preset).lower().strip()
    cfg = _ATMOSPHERE_PRESETS.get(key)
    if cfg is None:
        raise OpError(f"Unknown atmosphere preset '{preset}'. Choose from: {', '.join(_ATMOSPHERE_PRESETS)}.")
    scene = _scene()
    wcol = world_color if world_color is not None else cfg["world_color"]
    wstr = world_strength if world_strength is not None else cfg["world_strength"]
    _set_world(scene, wcol, wstr)

    sun_info = None
    if create_sun:
        sun = bpy.data.objects.get("ShadevaneAtmosSun")
        if sun is None or sun.type != "LIGHT" or sun.data.type != "SUN":
            if sun is not None:
                bpy.data.objects.remove(sun, do_unlink=True)
            ldata = bpy.data.lights.new("ShadevaneAtmosSun", type="SUN")
            sun = bpy.data.objects.new("ShadevaneAtmosSun", ldata)
            scene.collection.objects.link(sun)
        sun.data.energy = float(sun_energy if sun_energy is not None else cfg["sun_energy"])
        scol = _parse_color(sun_color if sun_color is not None else cfg["sun_color"])
        sun.data.color = scol[:3]
        rot = sun_rotation if sun_rotation is not None else cfg["sun_rotation"]
        sun.rotation_euler = [math.radians(a) for a in _vec3(rot, "sun_rotation")]
        sun_info = {"name": sun.name, "energy": round(float(sun.data.energy), 3),
                    "color": _r(sun.data.color), "rotation_deg": _r([math.degrees(a) for a in sun.rotation_euler], 2)}

    density = float(fog_density if fog_density is not None else cfg["fog_density"])
    fog_info = {"enabled": False, "density": 0.0, "color": None}
    world = scene.world
    if world is not None and world.use_nodes and world.node_tree is not None:
        nt = world.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), None)
        scatter = next((n for n in nt.nodes if n.type == "VOLUME_SCATTER"), None)
        if create_fog and density > 0 and out is not None:
            if scatter is None:
                scatter = nt.nodes.new("ShaderNodeVolumeScatter")
            fcol = _parse_color(fog_color if fog_color is not None else cfg["fog_color"])
            scatter.inputs["Color"].default_value = fcol
            scatter.inputs["Density"].default_value = density
            if not any(link.to_node == out and link.to_socket == out.inputs["Volume"] for link in nt.links):
                nt.links.new(scatter.outputs["Volume"], out.inputs["Volume"])
            fog_info = {"enabled": True, "density": density, "color": _r(fcol)}
        elif scatter is not None:
            for link in list(nt.links):
                if link.from_node == scatter:
                    nt.links.remove(link)
            nt.nodes.remove(scatter)

    exp = float(exposure if exposure is not None else cfg["exposure"])
    scene.view_settings.exposure = exp
    return {
        "preset": key,
        "world_color": _r(_parse_color(wcol)),
        "world_strength": round(float(wstr), 4),
        "sun": sun_info,
        "fog": fog_info,
        "exposure": exp,
    }


_MATERIAL_PRESETS = {
    "plaster": {"color": "#d8cfc0", "grime": "#8a7b68", "roughness": 0.88, "metallic": 0.0,
                "noise_scale": 6.0, "dirt": 0.35, "bump": 0.12},
    "cracked_plaster": {"color": "#cec4b4", "grime": "#6b5c4b", "roughness": 0.90, "metallic": 0.0,
                        "noise_scale": 8.0, "dirt": 0.45, "bump": 0.28, "cracks": True},
    "weathered_wood": {"color": "#7a4f30", "grime": "#3c2415", "roughness": 0.72, "metallic": 0.0,
                       "noise_scale": 14.0, "dirt": 0.40, "bump": 0.18, "grain": (1.0, 1.0, 0.12)},
    "rusty_metal": {"color": "#6b6660", "grime": "#8c3f1d", "roughness": 0.62, "metallic": 0.80,
                    "noise_scale": 10.0, "dirt": 0.55, "bump": 0.22},
    "asphalt": {"color": "#35383d", "grime": "#1b1c20", "roughness": 0.82, "metallic": 0.0,
                "noise_scale": 40.0, "dirt": 0.30, "bump": 0.25},
    "concrete": {"color": "#9a9a95", "grime": "#5f5f5b", "roughness": 0.85, "metallic": 0.0,
                 "noise_scale": 10.0, "dirt": 0.30, "bump": 0.15},
    "brick": {"color": "#9a4632", "grime": "#5c2b20", "roughness": 0.86, "metallic": 0.0,
              "noise_scale": 8.0, "dirt": 0.25, "bump": 0.30, "brick": True},
    "fabric": {"color": "#8c9a84", "grime": "#5c6654", "roughness": 0.92, "metallic": 0.0,
               "noise_scale": 30.0, "dirt": 0.20, "bump": 0.10},
    "foliage": {"color": "#4a6b3a", "grime": "#2e4624", "roughness": 0.75, "metallic": 0.0,
                "noise_scale": 16.0, "dirt": 0.30, "bump": 0.08},
    "dirty_glass": {"color": "#a8bcc4", "grime": "#5d6d70", "roughness": 0.18, "metallic": 0.0,
                    "noise_scale": 12.0, "dirt": 0.25, "bump": 0.03, "transmission": 0.85, "ior": 1.45},
    "puddle": {"color": "#1c2226", "grime": "#0e1215", "roughness": 0.03, "metallic": 0.0,
               "noise_scale": 5.0, "dirt": 0.0, "bump": 0.0, "coat": 1.0},
}


def _mix_color_node(nt, fac_socket, color_a, color_b):
    """Version-safe RGBA mix node (Blender 3.6 -> 5.x)."""
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    mix.inputs[0].default_value = 0.5
    mix.inputs[6].default_value = color_a
    mix.inputs[7].default_value = color_b
    nt.links.new(fac_socket, mix.inputs[0])
    return mix.outputs[2]


@handler("build_material")
def op_build_material(name, preset="plaster", color=None, roughness=None, metallic=None,
                      noise_scale=None, dirt=None, bump=None, assign_to=None):
    """Create a procedural weathered material from a named preset, optionally assigning it."""
    key = str(preset).lower().strip()
    cfg = _MATERIAL_PRESETS.get(key)
    if cfg is None:
        raise OpError(f"Unknown material preset '{preset}'. Choose from: {', '.join(_MATERIAL_PRESETS)}.")
    if not isinstance(name, str) or not name.strip():
        raise OpError("Material 'name' must be a non-empty string.")

    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    base = _parse_color(color) if color is not None else _parse_color(cfg["color"])
    grime = _parse_color(cfg["grime"])
    rough = float(roughness if roughness is not None else cfg["roughness"])
    metal = float(metallic if metallic is not None else cfg["metallic"])
    scale = float(noise_scale if noise_scale is not None else cfg["noise_scale"])
    dirt_amt = max(0.0, min(1.0, float(dirt if dirt is not None else cfg["dirt"])))
    bump_amt = max(0.0, float(bump if bump is not None else cfg["bump"]))

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["Object"], mapping.inputs["Vector"])
    if "grain" in cfg:
        mapping.inputs["Scale"].default_value = cfg["grain"]

    if cfg.get("brick"):
        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.inputs["Color1"].default_value = base
        brick.inputs["Color2"].default_value = grime
        brick.inputs["Mortar"].default_value = (0.35, 0.32, 0.28, 1.0)
        brick.inputs["Scale"].default_value = scale
        brick.inputs["Mortar Size"].default_value = 0.02
        nt.links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
        nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
        if bump_amt > 0:
            b = nt.nodes.new("ShaderNodeBump")
            b.inputs["Strength"].default_value = bump_amt
            b.inputs["Distance"].default_value = 0.05
            nt.links.new(brick.outputs["Fac"], b.inputs["Height"])
            nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

        height_socket = noise.outputs["Fac"]
        if cfg.get("cracks"):
            vor = nt.nodes.new("ShaderNodeTexVoronoi")
            vor.feature = "DISTANCE_TO_EDGE"
            vor.inputs["Scale"].default_value = max(1.0, scale * 0.55)
            nt.links.new(mapping.outputs["Vector"], vor.inputs["Vector"])
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.color_ramp.elements[0].position = 0.0
            ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
            ramp.color_ramp.elements[1].position = 0.035
            ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
            crack_mul = nt.nodes.new("ShaderNodeMath")
            crack_mul.operation = "MULTIPLY"
            nt.links.new(noise.outputs["Fac"], crack_mul.inputs[0])
            nt.links.new(ramp.outputs["Color"], crack_mul.inputs[1])
            height_socket = crack_mul.outputs["Value"]

        if dirt_amt > 0:
            mult = nt.nodes.new("ShaderNodeMath")
            mult.operation = "MULTIPLY"
            mult.inputs[1].default_value = dirt_amt
            nt.links.new(noise.outputs["Fac"], mult.inputs[0])
            mixed = _mix_color_node(nt, mult.outputs["Value"], base, grime)
            nt.links.new(mixed, bsdf.inputs["Base Color"])
        else:
            bsdf.inputs["Base Color"].default_value = base

        # Subtle roughness variation driven by the same noise.
        rmap = nt.nodes.new("ShaderNodeMapRange")
        rmap.inputs["From Min"].default_value = 0.0
        rmap.inputs["From Max"].default_value = 1.0
        rmap.inputs["To Min"].default_value = max(0.01, rough - 0.12)
        rmap.inputs["To Max"].default_value = min(1.0, rough + 0.12)
        nt.links.new(noise.outputs["Fac"], rmap.inputs["Value"])
        nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])

        if bump_amt > 0:
            b = nt.nodes.new("ShaderNodeBump")
            b.inputs["Strength"].default_value = bump_amt
            b.inputs["Distance"].default_value = 0.05
            nt.links.new(height_socket, b.inputs["Height"])
            nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])

    _set_socket(bsdf, "Metallic", metal)
    if "transmission" in cfg:
        _set_socket(bsdf, ("Transmission Weight", "Transmission"), float(cfg["transmission"]))
    if "ior" in cfg:
        _set_socket(bsdf, "IOR", float(cfg["ior"]))
    if "coat" in cfg:
        _set_socket(bsdf, ("Coat Weight", "Clearcoat"), float(cfg["coat"]))
    mat.diffuse_color = base
    mat.metallic = metal
    mat.roughness = rough

    assigned = []
    if assign_to is not None:
        targets = [assign_to] if isinstance(assign_to, str) else list(assign_to)
        for tname in targets:
            ob = _get_object(tname)
            if ob.type not in MATERIAL_TYPES or ob.data is None or not hasattr(ob.data, "materials"):
                raise OpError(f"Object '{tname}' cannot hold materials.")
            ob.data.materials.clear()
            ob.data.materials.append(mat)
            assigned.append(ob.name)
    summary = _material_summary(mat)
    summary.update({"preset": key, "assigned": assigned, "node_count": len(nt.nodes)})
    return summary


# ---------------------------------------------------------------------------
# Geometry Nodes presets & material graph recipes (0.7)
# ---------------------------------------------------------------------------

_GN_PRESETS = ("scatter_on_faces", "array_along_curve", "instance_points", "grid_array")
_MATERIAL_RECIPES = ("triplanar_mapping", "gradient_ramp", "emissive_mask", "pbr_surface")


def _gn_socket(collection, names):
    """First socket matching any candidate name (names differ across Blender versions)."""
    for name in (names if isinstance(names, (tuple, list)) else (names,)):
        sock = collection.get(name)
        if sock is not None:
            return sock
    return None


def _gn_set(node, names, value):
    sock = _gn_socket(node.inputs, names)
    if sock is None:
        return False
    try:
        sock.default_value = value
        return True
    except (TypeError, ValueError):
        return False


def _gn_link(nt, src, src_names, dst, dst_names):
    out = _gn_socket(src.outputs, src_names)
    inp = _gn_socket(dst.inputs, dst_names)
    if out is None or inp is None:
        raise OpError(
            f"Geometry Nodes socket mismatch: {src.bl_idname}.{src_names} -> "
            f"{dst.bl_idname}.{dst_names}."
        )
    nt.links.new(out, inp)


def _gn_optional_link(nt, src, src_names, dst, dst_names):
    out = _gn_socket(src.outputs, src_names)
    inp = _gn_socket(dst.inputs, dst_names)
    if out is not None and inp is not None:
        try:
            nt.links.new(out, inp)
            return True
        except (RuntimeError, TypeError):
            pass
    return False


def _gn_node(nt, *bl_idnames):
    for bl_idname in bl_idnames:
        try:
            return nt.nodes.new(bl_idname)
        except (AttributeError, RuntimeError, TypeError):
            continue
    raise OpError(f"None of the Geometry Nodes types {bl_idnames} is available in this Blender version.")


def _gn_group(name):
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    if hasattr(ng, "interface"):  # Blender 4.0+
        ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    else:  # Blender 3.6
        ng.inputs.new("NodeSocketGeometry", "Geometry")
        ng.outputs.new("NodeSocketGeometry", "Geometry")
    gin = ng.nodes.new("NodeGroupInput")
    gout = ng.nodes.new("NodeGroupOutput")
    return ng, gin, gout


def _gn_source_geometry(nt, source, size):
    """Node producing instance geometry: an existing object's mesh or a unit cube."""
    if source is not None:
        info = _gn_node(nt, "GeometryNodeObjectInfo")
        info.inputs["Object"].default_value = source
        _gn_set(info, ("As Instance",), False)
        return info, "Geometry"
    cube = _gn_node(nt, "GeometryNodeMeshCube")
    _gn_set(cube, ("Size",), (size * 2.0, size * 2.0, size * 2.0))
    return cube, "Mesh"


@handler("add_geo_nodes")
def op_add_geo_nodes(
    object, preset, source=None, density=20.0, distance=0.35, count=12,
    size=0.15, seed=42, spacing=1.0, count_x=4, count_y=4,
    length=5.0, realize=False, name=None,
):
    """Attach a Geometry Nodes preset modifier to a mesh or curve object."""
    key = str(preset).lower().strip()
    if key not in _GN_PRESETS:
        raise OpError(f"Unknown Geometry Nodes preset '{preset}'. Choose from: {', '.join(_GN_PRESETS)}.")
    ob = _get_object(object)
    if ob.type not in {"MESH", "CURVE"}:
        raise OpError(f"Geometry Nodes preset '{key}' needs a MESH or CURVE object, got {ob.type}.")
    density = max(0.01, float(density))
    distance = max(0.001, float(distance))
    count = max(1, min(int(count), 500))
    size = max(0.001, float(size))
    seed = int(seed)
    spacing = max(0.01, float(spacing))
    count_x = max(1, min(int(count_x), 100))
    count_y = max(1, min(int(count_y), 100))
    length = max(0.01, float(length))
    realize = bool(realize)
    src_ob = _get_object(source) if source else None
    if src_ob is not None and (src_ob.type != "MESH" or src_ob.data is None):
        raise OpError(f"Geometry Nodes source '{source}' must be a MESH object.")

    mod_name = name or f"ShadevaneGN_{key}"
    ng_name = f"Shadevane_{key}_{ob.name}"
    old = ob.modifiers.get(mod_name)
    if old is not None:
        ob.modifiers.remove(old)
    old_ng = bpy.data.node_groups.get(ng_name)
    if old_ng is not None and old_ng.users == 0:
        bpy.data.node_groups.remove(old_ng)
    ng, gin, gout = _gn_group(ng_name)
    nt = ng

    if key == "scatter_on_faces":
        if ob.type != "MESH":
            raise OpError("'scatter_on_faces' requires a MESH object.")
        dist = _gn_node(nt, "GeometryNodeDistributePointsOnFaces")
        _gn_link(nt, gin, "Geometry", dist, "Mesh")
        _gn_set(dist, ("Distance Min",), distance)
        _gn_set(dist, ("Density Max", "Density"), density)
        _gn_set(dist, ("Density Factor",), 1.0)
        _gn_set(dist, ("Seed",), seed)
        src_node, src_out = _gn_source_geometry(nt, src_ob, size)
        inst = _gn_node(nt, "GeometryNodeInstanceOnPoints")
        _gn_link(nt, dist, "Points", inst, "Points")
        _gn_link(nt, src_node, src_out, inst, "Instance")
        tail, out_name = inst, "Instances"
    elif key == "array_along_curve":
        if ob.type == "CURVE":
            curve_in, curve_out = gin, "Geometry"
        else:
            line = _gn_node(nt, "GeometryNodeCurvePrimitiveLine")
            _gn_set(line, ("Start",), (0.0, 0.0, 0.0))
            _gn_set(line, ("End",), (length, 0.0, 0.0))
            curve_in, curve_out = line, "Curve"
        resample = _gn_node(nt, "GeometryNodeResampleCurve")
        try:
            resample.mode = "COUNT"
        except (AttributeError, TypeError, ValueError):
            pass
        _gn_link(nt, curve_in, curve_out, resample, "Curve")
        _gn_set(resample, ("Count",), count)
        c2p = _gn_node(nt, "GeometryNodeCurveToPoints")
        try:
            c2p.mode = "EVALUATED"
        except (AttributeError, TypeError, ValueError):
            pass
        _gn_link(nt, resample, "Curve", c2p, "Curve")
        _gn_set(c2p, ("Count",), count)
        src_node, src_out = _gn_source_geometry(nt, src_ob, size)
        inst = _gn_node(nt, "GeometryNodeInstanceOnPoints")
        _gn_link(nt, c2p, "Points", inst, "Points")
        _gn_optional_link(nt, c2p, "Rotation", inst, "Rotation")
        _gn_link(nt, src_node, src_out, inst, "Instance")
        tail, out_name = inst, "Instances"
    elif key == "instance_points":
        if ob.type != "MESH":
            raise OpError("'instance_points' requires a MESH object.")
        m2p = _gn_node(nt, "GeometryNodeMeshToPoints")
        _gn_link(nt, gin, "Geometry", m2p, "Mesh")
        _gn_set(m2p, ("Radius",), 0.01)
        src_node, src_out = _gn_source_geometry(nt, src_ob, size)
        inst = _gn_node(nt, "GeometryNodeInstanceOnPoints")
        _gn_link(nt, m2p, "Points", inst, "Points")
        _gn_link(nt, src_node, src_out, inst, "Instance")
        tail, out_name = inst, "Instances"
    else:  # grid_array
        grid = _gn_node(nt, "GeometryNodeMeshGrid")
        _gn_set(grid, ("Size X",), (count_x - 1) * spacing)
        _gn_set(grid, ("Size Y",), (count_y - 1) * spacing)
        _gn_set(grid, ("Vertices X",), count_x)
        _gn_set(grid, ("Vertices Y",), count_y)
        m2p = _gn_node(nt, "GeometryNodeMeshToPoints")
        _gn_link(nt, grid, "Mesh", m2p, "Mesh")
        src_node, src_out = _gn_source_geometry(nt, src_ob, size)
        inst = _gn_node(nt, "GeometryNodeInstanceOnPoints")
        _gn_link(nt, m2p, "Points", inst, "Points")
        _gn_link(nt, src_node, src_out, inst, "Instance")
        tail, out_name = inst, "Instances"

    if realize:
        real = _gn_node(nt, "GeometryNodeRealizeInstances")
        _gn_link(nt, tail, out_name, real, "Geometry")
        tail, out_name = real, "Geometry"
    _gn_link(nt, tail, out_name, gout, "Geometry")

    mod = ob.modifiers.new(name=mod_name, type="NODES")
    mod.node_group = ng
    _update_view()
    return {
        "object": ob.name,
        "preset": key,
        "modifier": mod.name,
        "node_group": ng.name,
        "node_count": len(nt.nodes),
        "source": src_ob.name if src_ob else None,
        "realize": realize,
        "params": {
            "density": density, "distance": distance, "count": count, "size": size,
            "seed": seed, "spacing": spacing, "count_x": count_x, "count_y": count_y, "length": length,
        },
    }


@handler("edit_material_nodes")
def op_edit_material_nodes(
    material, recipe, color_a=None, color_b=None, scale=8.0, roughness=0.5,
    strength=2.0, threshold=0.6, axis="Z", displacement=0.0, assign_to=None,
):
    """Apply a procedural material graph recipe (triplanar_mapping, gradient_ramp, emissive_mask, pbr_surface)."""
    key = str(recipe).lower().strip()
    if key not in _MATERIAL_RECIPES:
        raise OpError(f"Unknown material recipe '{recipe}'. Choose from: {', '.join(_MATERIAL_RECIPES)}.")
    ca = _parse_color(color_a) if color_a is not None else _parse_color("#6b5a45")
    cb = _parse_color(color_b) if color_b is not None else _parse_color("#d9c5a0")
    scale = max(0.01, float(scale))
    roughness = max(0.0, min(1.0, float(roughness)))
    strength = max(0.0, float(strength))
    threshold = max(0.05, min(0.95, float(threshold)))
    displacement = max(0.0, float(displacement))
    axis = str(axis).upper().strip()
    if axis not in ("X", "Y", "Z"):
        raise OpError("'axis' must be X, Y or Z.")
    if not isinstance(material, str) or not material.strip():
        raise OpError("Material 'material' must be a non-empty string.")

    mat = bpy.data.materials.get(material) or bpy.data.materials.new(material)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _set_socket(bsdf, "Roughness", roughness)
    tc = nt.nodes.new("ShaderNodeTexCoord")

    if key == "triplanar_mapping":
        # Three axis-projected noises blended by the absolute world normal.
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(geom.outputs["Normal"], sep.inputs["Vector"])
        noises, weights = [], []
        for channel, mask in (("X", (1.0, 0.0, 0.0)), ("Y", (0.0, 1.0, 0.0)), ("Z", (0.0, 0.0, 1.0))):
            vm = nt.nodes.new("ShaderNodeVectorMath")
            vm.operation = "MULTIPLY"
            vm.inputs[1].default_value = tuple(v * scale for v in mask)
            nt.links.new(tc.outputs["Object"], vm.inputs[0])
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = 1.0
            noise.inputs["Detail"].default_value = 4.0
            nt.links.new(vm.outputs["Vector"], noise.inputs["Vector"])
            noises.append(noise)
            abs_n = nt.nodes.new("ShaderNodeMath")
            abs_n.operation = "ABSOLUTE"
            nt.links.new(sep.outputs[channel], abs_n.inputs[0])
            weights.append(abs_n)
        wsum = nt.nodes.new("ShaderNodeMath")
        wsum.operation = "ADD"
        nt.links.new(weights[0].outputs["Value"], wsum.inputs[0])
        nt.links.new(weights[1].outputs["Value"], wsum.inputs[1])
        wsum2 = nt.nodes.new("ShaderNodeMath")
        wsum2.operation = "ADD"
        nt.links.new(wsum.outputs["Value"], wsum2.inputs[0])
        nt.links.new(weights[2].outputs["Value"], wsum2.inputs[1])
        safe = nt.nodes.new("ShaderNodeMath")
        safe.operation = "MAXIMUM"
        safe.inputs[1].default_value = 1e-4
        nt.links.new(wsum2.outputs["Value"], safe.inputs[0])
        accum = None
        for noise, weight in zip(noises, weights):
            mul = nt.nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            nt.links.new(noise.outputs["Fac"], mul.inputs[0])
            nt.links.new(weight.outputs["Value"], mul.inputs[1])
            if accum is None:
                accum = mul.outputs["Value"]
            else:
                add = nt.nodes.new("ShaderNodeMath")
                add.operation = "ADD"
                nt.links.new(accum, add.inputs[0])
                nt.links.new(mul.outputs["Value"], add.inputs[1])
                accum = add.outputs["Value"]
        div = nt.nodes.new("ShaderNodeMath")
        div.operation = "DIVIDE"
        nt.links.new(accum, div.inputs[0])
        nt.links.new(safe.outputs["Value"], div.inputs[1])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = ca
        ramp.color_ramp.elements[1].color = cb
        nt.links.new(div.outputs["Value"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    elif key == "gradient_ramp":
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = ca
        ramp.color_ramp.elements[1].color = cb
        nt.links.new(sep.outputs[axis], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    elif key == "emissive_mask":
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = scale
        noise.inputs["Detail"].default_value = 3.0
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = max(0.0, threshold - 0.05)
        ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        ramp.color_ramp.elements[1].position = min(1.0, threshold + 0.05)
        ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        mixed = _mix_color_node(nt, ramp.outputs["Color"], ca, cb)
        nt.links.new(mixed, bsdf.inputs["Base Color"])
        _set_socket(bsdf, ("Emission Color", "Emission"), cb)
        em_sock = _gn_socket(bsdf.inputs, ("Emission Strength",))
        if em_sock is not None:
            mult = nt.nodes.new("ShaderNodeMath")
            mult.operation = "MULTIPLY"
            mult.inputs[1].default_value = strength
            nt.links.new(ramp.outputs["Color"], mult.inputs[0])
            nt.links.new(mult.outputs["Value"], em_sock)
    else:  # pbr_surface — macro/micro albedo + roughness map + bump/normal + optional displacement
        macro = nt.nodes.new("ShaderNodeTexNoise")
        macro.inputs["Scale"].default_value = scale
        macro.inputs["Detail"].default_value = 4.0
        macro.inputs["Roughness"].default_value = 0.65
        nt.links.new(tc.outputs["Object"], macro.inputs["Vector"])
        micro = nt.nodes.new("ShaderNodeTexNoise")
        micro.inputs["Scale"].default_value = scale * 8.0
        micro.inputs["Detail"].default_value = 6.0
        micro.inputs["Roughness"].default_value = 0.7
        nt.links.new(tc.outputs["Object"], micro.inputs["Vector"])

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = ca
        ramp.color_ramp.elements[1].color = cb
        nt.links.new(macro.outputs["Fac"], ramp.inputs["Fac"])
        # Subtle cavity darkening from the same macro height field.
        cavity = nt.nodes.new("ShaderNodeMapRange")
        cavity.inputs["From Min"].default_value = 0.2
        cavity.inputs["From Max"].default_value = 0.8
        cavity.inputs["To Min"].default_value = 0.78
        cavity.inputs["To Max"].default_value = 1.0
        nt.links.new(macro.outputs["Fac"], cavity.inputs["Value"])
        albedo = nt.nodes.new("ShaderNodeMix")
        albedo.data_type = "RGBA"
        albedo.blend_type = "MULTIPLY"
        albedo.inputs[0].default_value = 1.0
        nt.links.new(ramp.outputs["Color"], albedo.inputs[6])
        nt.links.new(cavity.outputs["Result"], albedo.inputs[7])
        nt.links.new(albedo.outputs[2], bsdf.inputs["Base Color"])

        # Roughness varies per pixel (microfacet scatter), not one flat scalar.
        rmap = nt.nodes.new("ShaderNodeMapRange")
        rmap.clamp = True
        rmap.inputs["From Min"].default_value = 0.2
        rmap.inputs["From Max"].default_value = 0.8
        rmap.inputs["To Min"].default_value = max(0.02, roughness - 0.2)
        rmap.inputs["To Max"].default_value = min(1.0, roughness + 0.2)
        nt.links.new(micro.outputs["Fac"], rmap.inputs["Value"])
        nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = min(1.0, strength * 0.25)
        bump.inputs["Distance"].default_value = 0.01
        nt.links.new(micro.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        if displacement > 0.0:
            disp = nt.nodes.new("ShaderNodeDisplacement")
            disp.inputs["Midlevel"].default_value = 0.5
            disp.inputs["Scale"].default_value = displacement
            nt.links.new(macro.outputs["Fac"], disp.inputs["Height"])
            nt.links.new(disp.outputs["Displacement"], out.inputs["Displacement"])
            _set_displacement_method(mat, "BOTH")

    mat.diffuse_color = ca
    assigned = _assign_material_to_objects(mat, assign_to)
    summary = _material_summary(mat)
    summary.update({"recipe": key, "node_count": len(nt.nodes), "assigned": assigned})
    if displacement > 0.0:
        summary["displacement"] = {"scale": displacement, "method": _get_displacement_method(mat)}
    return summary


# ---------------------------------------------------------------------------
# PBR texture sets (local image maps, no network access)
# ---------------------------------------------------------------------------

def _set_displacement_method(mat, method):
    """Set Cycles displacement mode across Blender 3.6 -> 5.x."""
    for owner in (mat, getattr(mat, "cycles", None)):
        if owner is not None and hasattr(owner, "displacement_method"):
            try:
                setattr(owner, "displacement_method", method)
                return True
            except (TypeError, ValueError):
                continue
    return False


def _get_displacement_method(mat):
    for owner in (mat, getattr(mat, "cycles", None)):
        if owner is not None and hasattr(owner, "displacement_method"):
            try:
                return str(getattr(owner, "displacement_method"))
            except Exception:  # noqa: BLE001
                pass
    return None


def _find_texture(filepath, label):
    """Resolve a local texture path (absolute or relative to the bridge output dir)."""
    raw = bpy.path.abspath(str(filepath).strip())
    cand = raw if os.path.isabs(raw) else os.path.join(_output_dir(), raw)
    cand = os.path.normpath(cand)
    if not os.path.isfile(cand):
        raise OpError(
            f"{label} texture not found: '{cand}'. "
            "Relative paths resolve against the bridge output folder; absolute paths are used as-is."
        )
    return cand


def _load_texture(path, non_color=False):
    img = bpy.data.images.load(path, check_existing=True)
    if non_color:
        try:
            img.colorspace_settings.name = "Non-Color"
        except (TypeError, ValueError):
            pass
    return img


def _assign_material_to_objects(mat, assign_to):
    assigned = []
    if assign_to is not None:
        targets = [assign_to] if isinstance(assign_to, str) else list(assign_to)
        for tname in targets:
            ob = _get_object(tname)
            if ob.type not in MATERIAL_TYPES or ob.data is None or not hasattr(ob.data, "materials"):
                raise OpError(f"Object '{tname}' cannot hold materials.")
            ob.data.materials.clear()
            ob.data.materials.append(mat)
            assigned.append(ob.name)
    return assigned


@handler("apply_pbr_material")
def op_apply_pbr_material(
    name, base_color=None, roughness=None, metallic=None, normal=None,
    ao=None, displacement=None, arm=None, uv_scale=1.0, normal_strength=1.0,
    ao_strength=0.5, displacement_scale=0.05, true_displacement=False,
    color=None, roughness_default=0.5, metallic_default=0.0, assign_to=None,
):
    """Wire a local PBR texture set (base color / roughness / metallic / normal / AO / displacement)."""
    if not isinstance(name, str) or not name.strip():
        raise OpError("Material 'name' must be a non-empty string.")

    specs = (
        ("base_color", base_color, False),
        ("roughness", roughness, True),
        ("metallic", metallic, True),
        ("normal", normal, True),
        ("ao", ao, True),
        ("displacement", displacement, True),
        ("arm", arm, True),
    )
    paths = {}
    for label, raw, non_color in specs:
        if raw is not None and str(raw).strip():
            paths[label] = (_find_texture(raw, label), non_color)
    if not paths:
        raise OpError(
            "Provide at least one texture path (base_color, roughness, metallic, normal, "
            "ao, displacement, or arm)."
        )

    s = max(0.001, float(uv_scale))
    normal_strength = max(0.0, float(normal_strength))
    ao_strength = max(0.0, min(1.0, float(ao_strength)))
    displacement_scale = float(displacement_scale)
    roughness_default = max(0.0, min(1.0, float(roughness_default)))
    metallic_default = max(0.0, min(1.0, float(metallic_default)))

    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _set_socket(bsdf, "Roughness", roughness_default)
    _set_socket(bsdf, "Metallic", metallic_default)

    if color is not None:
        rgba = _parse_color(color)
        _set_socket(bsdf, "Base Color", rgba)
        mat.diffuse_color = rgba

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (s, s, s)
    nt.links.new(tc.outputs["UV"], mapping.inputs["Vector"])

    def _tex_node(label):
        path, non_color = paths[label]
        node = nt.nodes.new("ShaderNodeTexImage")
        node.label = f"Shadevane_{label}"
        node.image = _load_texture(path, non_color=non_color)
        nt.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node.outputs["Color"]

    def _channel_split(color_socket):
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(color_socket, sep.inputs["Color"])
        return sep.outputs["Red"], sep.outputs["Green"], sep.outputs["Blue"]

    # Albedo (sRGB), optionally darkened by an AO map or the R channel of a packed ARM map.
    albedo_sock = _tex_node("base_color") if "base_color" in paths else None
    arm_ao = arm_rough = arm_metal = None
    if "arm" in paths:
        arm_ao, arm_rough, arm_metal = _channel_split(_tex_node("arm"))

    ao_sock = _tex_node("ao") if "ao" in paths else arm_ao
    if albedo_sock is not None and ao_sock is not None and ao_strength > 0.0:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = ao_strength
        nt.links.new(albedo_sock, mix.inputs[6])
        nt.links.new(ao_sock, mix.inputs[7])
        albedo_sock = mix.outputs[2]
    if albedo_sock is not None:
        nt.links.new(albedo_sock, bsdf.inputs["Base Color"])

    rough_sock = _tex_node("roughness") if "roughness" in paths else arm_rough
    if rough_sock is not None:
        nt.links.new(rough_sock, bsdf.inputs["Roughness"])
    metal_sock = _tex_node("metallic") if "metallic" in paths else arm_metal
    if metal_sock is not None:
        nt.links.new(metal_sock, bsdf.inputs["Metallic"])

    # Tangent-space normal map -> BSDF Normal; optional height/bump chained on top.
    normal_out = None
    if "normal" in paths:
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(_tex_node("normal"), nmap.inputs["Color"])
        normal_out = nmap.outputs["Normal"]
    disp_sock = _tex_node("displacement") if "displacement" in paths else None
    if disp_sock is not None:
        if normal_strength > 0.0 and "normal" not in paths:
            bump = nt.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = min(1.0, abs(displacement_scale) * 4.0)
            bump.inputs["Distance"].default_value = abs(displacement_scale)
            nt.links.new(disp_sock, bump.inputs["Height"])
            normal_out = bump.outputs["Normal"]
        disp = nt.nodes.new("ShaderNodeDisplacement")
        disp.inputs["Midlevel"].default_value = 0.5
        disp.inputs["Scale"].default_value = displacement_scale
        nt.links.new(disp_sock, disp.inputs["Height"])
        nt.links.new(disp.outputs["Displacement"], out.inputs["Displacement"])
        if true_displacement:
            _set_displacement_method(mat, "BOTH")
    if normal_out is not None:
        nt.links.new(normal_out, bsdf.inputs["Normal"])

    assigned = _assign_material_to_objects(mat, assign_to)
    summary = _material_summary(mat)
    summary.update({
        "maps": sorted(paths),
        "uv_scale": s,
        "normal_strength": normal_strength,
        "ao_strength": ao_strength,
        "displacement": (
            {"scale": displacement_scale, "true_displacement": bool(true_displacement),
             "method": _get_displacement_method(mat)}
            if disp_sock is not None else None
        ),
        "node_count": len(nt.nodes),
        "assigned": assigned,
    })
    return summary


# ---------------------------------------------------------------------------
# Game-dev helpers (LODs, collision meshes, UV packing)
# ---------------------------------------------------------------------------

def _evaluated_mesh(ob):
    """Bake modifiers into a standalone Mesh without relying on bpy.ops context."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_ob = ob.evaluated_get(depsgraph)
    try:
        return bpy.data.meshes.new_from_object(
            eval_ob, preserve_all_data_layers=True, depsgraph=depsgraph
        )
    except TypeError:  # older Blender builds
        return bpy.data.meshes.new_from_object(eval_ob)


def _mesh_triangles(mesh):
    return sum(max(0, len(p.vertices) - 2) for p in mesh.polygons)


def _decimated_copy(mesh, ratio):
    """Return a mesh with DECIMATE COLLAPSE applied, using only the data API."""
    ratio = max(0.001, min(1.0, float(ratio)))
    if ratio >= 0.999:
        return mesh.copy()
    tmp_ob = bpy.data.objects.new("_shadevane_decimate_tmp", mesh)
    _scene().collection.objects.link(tmp_ob)
    try:
        mod = tmp_ob.modifiers.new("Decimate", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        try:
            mod.use_collapse_triangulate = False
        except AttributeError:
            pass
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_ob = tmp_ob.evaluated_get(depsgraph)
        return bpy.data.meshes.new_from_object(
            eval_ob, preserve_all_data_layers=True, depsgraph=depsgraph
        )
    finally:
        bpy.data.objects.remove(tmp_ob, do_unlink=True)


def _drop_mesh(mesh):
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _link_like(source, new_ob, name):
    new_ob.name = name
    new_ob.matrix_world = source.matrix_world.copy()
    cols = list(source.users_collection)
    if cols:
        for coll in cols:
            coll.objects.link(new_ob)
    else:
        _link_object(new_ob)
    return new_ob


@handler("optimize_mesh")
def op_optimize_mesh(object, target_triangles=None, ratio=None, lod_count=0,
                     lod_floor=0.2, keep_original=False):
    """Decimate a mesh to a triangle budget and optionally generate LOD copies."""
    ob = _get_object(object)
    if ob.type != "MESH" or ob.data is None:
        raise OpError(f"Object '{object}' is not a mesh (type={ob.type}).")
    src = _evaluated_mesh(ob)
    before = _mesh_triangles(src)
    if before <= 0:
        _drop_mesh(src)
        raise OpError(f"Mesh '{object}' has no triangles to optimize.")

    if target_triangles is not None:
        budget = int(target_triangles)
        if budget < 1:
            _drop_mesh(src)
            raise OpError("target_triangles must be >= 1.")
        decimate_ratio = min(1.0, budget / before)
    elif ratio is not None:
        decimate_ratio = max(0.001, min(1.0, float(ratio)))
    else:
        _drop_mesh(src)
        raise OpError("Provide target_triangles or ratio.")

    optimized = _decimated_copy(src, decimate_ratio)
    after = _mesh_triangles(optimized)
    base_name = ob.name
    if keep_original:
        result_ob = _link_like(ob, bpy.data.objects.new(base_name + "_OPT", optimized), base_name + "_OPT")
        result_ob["shadevane_optimized_from"] = base_name
        result_ob["shadevane_triangles"] = after
        target = result_ob.name
    else:
        old_mesh = ob.data
        for mod in list(ob.modifiers):
            ob.modifiers.remove(mod)
        ob.data = optimized
        _drop_mesh(old_mesh)
        target = ob.name
    _drop_mesh(src)
    _update_view()

    lods = []
    count = max(0, min(8, int(lod_count or 0)))
    floor = max(0.01, min(0.95, float(lod_floor)))
    for level in range(1, count + 1):
        lod_target = max(4, int(after * max(floor, 0.5 ** level)))
        lod_ratio = min(1.0, lod_target / max(1, after))
        lod_mesh = _decimated_copy(optimized, lod_ratio)
        lod_name = f"{base_name}_LOD{level}"
        lod_ob = _link_like(ob, bpy.data.objects.new(lod_name, lod_mesh), lod_name)
        lod_ob["shadevane_lod"] = level
        lod_ob["shadevane_lod_base"] = base_name
        lod_ob.hide_render = True
        lods.append({"name": lod_ob.name, "lod": level, "triangles": _mesh_triangles(lod_mesh),
                     "ratio": round(lod_ratio, 4), "hide_render": True})

    return {
        "object": target,
        "source": base_name,
        "triangles_before": before,
        "triangles_after": after,
        "ratio": round(after / before, 4),
        "lods": lods,
        "keep_original": bool(keep_original),
    }


@handler("create_collision_mesh")
def op_create_collision_mesh(object, shape="CONVEX_HULL", name=None, hide_render=True):
    """Create a named collision proxy (CONVEX_HULL, BOX or MESH_COPY)."""
    ob = _get_object(object)
    if ob.type != "MESH" or ob.data is None:
        raise OpError(f"Object '{object}' is not a mesh (type={ob.type}).")
    key = str(shape or "CONVEX_HULL").upper().replace("-", "_").replace(" ", "_")
    if key not in {"CONVEX_HULL", "BOX", "MESH_COPY"}:
        raise OpError(f"Unknown collision shape '{shape}'. Use CONVEX_HULL, BOX or MESH_COPY.")
    src = _evaluated_mesh(ob)
    suffix = {"CONVEX_HULL": "UCX", "BOX": "UBX", "MESH_COPY": "COL"}[key]
    coll_name = name or f"{ob.name}_{suffix}"

    if key == "MESH_COPY":
        mesh = src.copy()
    elif key == "BOX":
        coords = [v.co for v in src.vertices]
        if not coords:
            _drop_mesh(src)
            raise OpError(f"Mesh '{object}' has no vertices.")
        mins = [min(c[i] for c in coords) for i in range(3)]
        maxs = [max(c[i] for c in coords) for i in range(3)]
        x0, y0, z0 = mins
        x1, y1, z1 = maxs
        mesh = bpy.data.meshes.new(coll_name)
        mesh.from_pydata(
            [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            [],
            [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
        )
        mesh.update()
    else:  # CONVEX_HULL
        bm = bmesh.new()
        try:
            bm.from_mesh(src)
            if len(bm.verts) < 4:
                raise OpError(f"Mesh '{object}' has too few vertices for a convex hull.")
            res = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
            unwanted = [g for k in ("geom_interior", "geom_unused") for g in res.get(k, [])]
            unwanted = [g for g in unwanted if g.is_valid]
            if unwanted:
                bmesh.ops.delete(bm, geom=unwanted, context="VERTS")
            mesh = bpy.data.meshes.new(coll_name)
            bm.to_mesh(mesh)
            mesh.update()
        except OpError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise OpError(f"Convex hull failed for '{object}': {exc}") from exc
        finally:
            bm.free()
    _drop_mesh(src)

    coll_ob = _link_like(ob, bpy.data.objects.new(coll_name, mesh), coll_name)
    coll_ob["shadevane_collision"] = key
    coll_ob["shadevane_collision_source"] = ob.name
    coll_ob.hide_render = bool(hide_render)
    _update_view()
    return {
        "object": coll_ob.name,
        "source": ob.name,
        "shape": key,
        "triangles": _mesh_triangles(mesh),
        "collision_flag": key,
        "hide_render": bool(coll_ob.hide_render),
    }


@handler("pack_uvs")
def op_pack_uvs(object, island_margin=0.02, uv_layer=None):
    """Project connected faces into a padded UV atlas (no edit-mode context needed)."""
    ob = _get_object(object)
    if ob.type != "MESH" or ob.data is None:
        raise OpError(f"Object '{object}' is not a mesh (type={ob.type}).")
    mesh = ob.data
    polys = list(mesh.polygons)
    if not polys:
        raise OpError(f"Mesh '{object}' has no faces to unwrap.")
    margin = max(0.0, min(0.2, float(island_margin)))

    def dominant_axis(normal):
        ax = max(range(3), key=lambda i: abs(normal[i]))
        return (ax, 1 if normal[ax] >= 0 else -1)

    def project(co, ax):
        if ax == 0:
            return (co.y, co.z)
        if ax == 1:
            return (co.x, co.z)
        return (co.x, co.y)

    axes = [dominant_axis(p.normal) for p in polys]
    edge_faces = collections.defaultdict(list)
    for idx, poly in enumerate(polys):
        for key in poly.edge_keys:
            edge_faces[key].append(idx)

    seen = set()
    islands = []
    for seed in range(len(polys)):
        if seed in seen:
            continue
        seen.add(seed)
        group = [seed]
        stack = [seed]
        while stack:
            cur = stack.pop()
            for key in polys[cur].edge_keys:
                for nb in edge_faces.get(key, ()):
                    if nb not in seen and axes[nb] == axes[cur]:
                        seen.add(nb)
                        group.append(nb)
                        stack.append(nb)
        ax = axes[seed][0]
        faces = []
        xmin = ymin = float("inf")
        xmax = ymax = float("-inf")
        area = 0.0
        for idx in group:
            pts = []
            for vi in polys[idx].vertices:
                u, v = project(mesh.vertices[vi].co, ax)
                pts.append((u, v))
                xmin, xmax = min(xmin, u), max(xmax, u)
                ymin, ymax = min(ymin, v), max(ymax, v)
            faces.append((idx, pts))
        w, h = max(1e-6, xmax - xmin), max(1e-6, ymax - ymin)
        area = sum(
            abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                    for i in range(len(pts)))) * 0.5
            for _, pts in faces
        )
        islands.append({
            "axis": "XYZ"[ax] + ("+" if axes[seed][1] > 0 else "-"),
            "faces": faces,
            "origin": (xmin, ymin),
            "width": w,
            "height": h,
            "area": area,
        })

    # Shelf-pack once with zero padding to find the uniform scale that fits [0, 1 - 2*margin].
    def shelf_pack(items, pad):
        placements = []
        cursor_x = pad
        cursor_y = pad
        shelf_h = 0.0
        for isl in items:
            w, h = isl["width"], isl["height"]
            if cursor_x > pad and cursor_x + w + pad > 1.0:
                cursor_x = pad
                cursor_y += shelf_h + pad
                shelf_h = 0.0
            placements.append((cursor_x, cursor_y))
            cursor_x += w + pad
            shelf_h = max(shelf_h, h)
        return placements, cursor_y + shelf_h + pad

    ordered = sorted(islands, key=lambda i: i["height"], reverse=True)
    _, raw_h = shelf_pack(ordered, 0.0)
    raw_w = sum(i["width"] for i in ordered)
    span = max(1e-6, 1.0 - 2.0 * margin)
    scale = min(span / max(raw_w, 1e-6), span / max(raw_h, 1e-6), 1.0)
    placements = shelf_pack(
        [{**i, "width": i["width"] * scale, "height": i["height"] * scale} for i in ordered], margin
    )[0]
    by_index = {}
    for isl, pos in zip(ordered, placements):
        for idx, _ in isl["faces"]:
            by_index[idx] = (isl, pos)

    uv = mesh.uv_layers.get(uv_layer) if uv_layer else mesh.uv_layers.active
    if uv is None:
        uv = mesh.uv_layers.new(name=uv_layer or "UVMap")
    coverage = 0.0
    for idx, poly in enumerate(polys):
        isl, (ox, oy) = by_index[idx]
        xmin, ymin = isl["origin"]
        for loop_idx, vi in zip(range(poly.loop_start, poly.loop_start + poly.loop_total), poly.vertices):
            u, v = project(mesh.vertices[vi].co, isl["axis"][0])
            uv.data[loop_idx].uv = ((u - xmin) * scale + ox, (v - ymin) * scale + oy)
        coverage += isl["area"] * scale * scale / len(isl["faces"])

    mesh.update()
    return {
        "object": ob.name,
        "uv_layer": uv.name,
        "islands": len(islands),
        "faces": len(polys),
        "margin": margin,
        "coverage": round(min(1.0, coverage), 4),
    }
