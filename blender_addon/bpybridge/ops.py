"""Scene operations executed on Blender's main thread.

Every RPC method is a plain function registered with ``@handler(name)``.
Handlers receive keyword arguments and must return JSON-serialisable data.
Raise :class:`OpError` for user-facing failures (reported cleanly to the agent).
"""

from __future__ import annotations

import base64
import contextlib
import difflib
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
        path = os.path.join(tempfile.gettempdir(), "bpybridge")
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
    return {
        "pong": True,
        "bridge_version": bridge.VERSION,
        "blender_version": bpy.app.version_string,
        "background": bool(bpy.app.background),
        "file": bpy.data.filepath or None,
        "scene": _scene().name,
    }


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
            entry["modifiers"] = [{"name": m.name, "type": m.type} for m in ob.modifiers]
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
            "Edit > Preferences > Add-ons > BpyBridge, or use the high-level tools."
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


@handler("delete_objects")
def op_delete_objects(names, include_children=False):
    """Delete objects by name."""
    if isinstance(names, str):
        names = [names]
    if not names:
        raise OpError("Provide at least one object name in 'names'.")
    deleted, not_found = [], []
    for name in names:
        ob = bpy.data.objects.get(name)
        if ob is None:
            not_found.append(name)
            continue
        targets = [ob]
        if include_children:
            stack = list(ob.children)
            while stack:
                child = stack.pop()
                targets.append(child)
                stack.extend(child.children)
        for target in targets:
            if target.name not in bpy.data.objects:
                continue
            label = target.name
            bpy.data.objects.remove(target, do_unlink=True)
            deleted.append(label)
    if not deleted and not_found:
        raise OpError(f"No objects deleted. Not found: {', '.join(not_found)}. Use get_scene_info to list object names.")
    return {"deleted": deleted, "not_found": not_found, "remaining_objects": len(_scene().objects)}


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
        r.image_settings.file_format = fmt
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


@handler("render_image")
def op_render_image(
    filepath=None, camera=None, resolution_x=None, resolution_y=None, engine=None,
    samples=None, frame=None, film_transparent=None, return_base64=False,
):
    """Render a still image of the current scene and return the file path."""
    scene = _scene()
    r = scene.render
    overrides = {
        "engine": engine, "resolution_x": resolution_x, "resolution_y": resolution_y,
        "samples": samples, "film_transparent": film_transparent, "camera": camera,
    }
    overrides = {k: v for k, v in overrides.items() if v is not None}
    if overrides:
        op_set_render_settings(**overrides)
    if frame is not None:
        scene.frame_set(int(frame))
    if scene.camera is None:
        raise OpError("No camera in the scene. Create one with create_camera, then render again.")
    path = _resolve_path(filepath, f"render_{time.strftime('%Y%m%d-%H%M%S')}.png")
    ext = os.path.splitext(path)[1].lower()
    r.image_settings.file_format = "JPEG" if ext in (".jpg", ".jpeg") else "PNG"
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
    tmp = os.path.join(tempfile.gettempdir(), f"bpybridge-shot-{uuid.uuid4().hex}.png")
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


@handler("render_multiview")
def op_render_multiview(
    views=None, target=None, distance=None, name_prefix="inspect",
    filepath=None, resolution_x=640, resolution_y=400, samples=24,
    engine=None, return_base64=False,
):
    """Render several angles of the scene in one call for visual inspection."""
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
    cam_data = bpy.data.cameras.new("BpyBridgeInspectCam")
    cam_data.lens = 45
    cam = bpy.data.objects.new("BpyBridgeInspectCam", cam_data)
    scene.collection.objects.link(cam)
    r = scene.render
    saved = {
        "camera": scene.camera,
        "filepath": r.filepath,
        "file_format": r.image_settings.file_format,
        "engine": r.engine,
        "resolution_x": r.resolution_x,
        "resolution_y": r.resolution_y,
        "resolution_percentage": r.resolution_percentage,
        "samples": getattr(scene.cycles, "samples", None) if hasattr(scene, "cycles") else None,
    }
    scene.camera = cam
    rendered = []
    try:
        for view in selected:
            direction = Vector(_VIEW_DIRECTIONS[view]).normalized()
            cam.location = aim + direction * dist
            cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
            path = os.path.join(out_dir, f"{prefix}_{view}.png")
            info = op_render_image(
                filepath=path, resolution_x=resolution_x, resolution_y=resolution_y,
                samples=samples, engine=engine, return_base64=return_base64,
            )
            info["view"] = view
            rendered.append(info)
    finally:
        scene.camera = saved["camera"]
        r.filepath = saved["filepath"]
        r.image_settings.file_format = saved["file_format"]
        r.engine = saved["engine"]
        r.resolution_x = saved["resolution_x"]
        r.resolution_y = saved["resolution_y"]
        r.resolution_percentage = saved["resolution_percentage"]
        if saved["samples"] is not None and hasattr(scene, "cycles"):
            scene.cycles.samples = saved["samples"]
        bpy.data.objects.remove(cam, do_unlink=True)
        bpy.data.cameras.remove(cam_data, do_unlink=True)
    return {
        "target": [round(float(v), 4) for v in aim],
        "distance": round(dist, 4),
        "views": rendered,
        "count": len(rendered),
        "camera_restored": True,
    }


@handler("create_checkpoint")
def op_create_checkpoint(name=None, filepath=None):
    """Save a safe .blend snapshot copy without changing the open file."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    label = str(name).strip() if name else f"checkpoint_{stamp}"
    path = _resolve_path(filepath, f"{label}.blend" if label else f"checkpoint_{stamp}.blend")
    if not path.lower().endswith(".blend"):
        path += ".blend"
    _call_op(bpy.ops.wm, "save_as_mainfile", filepath=path, copy=True)
    if not os.path.exists(path):
        raise OpError(f"Checkpoint did not write a file at '{path}'.")
    entry = {
        "name": label,
        "filepath": path,
        "size_bytes": os.path.getsize(path),
        "created_at": time.time(),
        "current_file": bpy.data.filepath or None,
    }
    bridge._state.checkpoints.appendleft(entry)
    entry["note"] = (
        "Snapshot saved as a copy; the open scene is unchanged. "
        "To roll back, open this .blend file in Blender."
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


@handler("get_request_history")
def op_get_request_history(limit=25):
    """Return recent mutating requests for auditing and checkpoint planning."""
    items = list(bridge._state.request_history)[: max(1, min(int(limit), 100))]
    return {
        "count": len(items),
        "total_served": bridge._state.requests_served,
        "history": items,
    }
