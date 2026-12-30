"""Blender-side renderer for scripts/make_launch_video.py (headless only).

Invoked as:
    blender --background --factory-startup --python scripts/launch_video_blender.py -- <config.json>

Renders a short Cycles orbit of dist/demo_scene.blend, then assembles a VSE
timeline with title cards, Ken Burns gallery shots, captions and an AAC soundtrack.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def strips_of(scene):
    se = scene.sequence_editor_create()
    return getattr(se, "strips", None) or se.sequences


def set_duration(strip, duration):
    strip.frame_final_duration = duration
    return strip


def fade(strip, start, duration, fade_in=10, fade_out=10):
    strip.blend_type = "ALPHA_OVER"
    keys = []
    if fade_in > 0:
        keys += [(start, 0.0), (start + fade_in, 1.0)]
    else:
        keys.append((start, 1.0))
    if fade_out > 0:
        keys += [(start + duration - fade_out, 1.0), (start + duration - 1, 0.0)]
    else:
        keys.append((start + duration - 1, 1.0))
    for frame, alpha in keys:
        strip.blend_alpha = alpha
        strip.keyframe_insert(data_path="blend_alpha", frame=frame)


def add_image(coll, name, path, channel, start, duration, blend_alpha=None):
    kwargs = dict(name=name, filepath=str(path), channel=channel, frame_start=start)
    if hasattr(coll, "new_image"):
        try:
            strip = coll.new_image(**kwargs, fit_method="ORIGINAL")
        except TypeError:  # older Blender without fit_method
            strip = coll.new_image(**kwargs)
    else:
        strip = coll.new_image(name, str(path), channel, start)
    set_duration(strip, duration)
    strip.blend_type = "ALPHA_OVER"
    if blend_alpha is not None:
        for frame, alpha in blend_alpha:
            strip.blend_alpha = alpha
            strip.keyframe_insert(data_path="blend_alpha", frame=frame)
    else:
        strip.blend_alpha = 1.0
    return strip


def ken_burns(strip, img_size, render_size, start, duration, zoom_from=1.02, zoom_to=1.12,
              pan_from=(-18.0, 8.0), pan_to=(18.0, -8.0)):
    """Fill the frame and animate a slow zoom + pan (scale on native image pixels)."""
    iw, ih = img_size
    rw, rh = render_size
    base = max(rw / iw, rh / ih)
    strip.transform.origin = (0.5, 0.5)
    for frame, zoom, (ox, oy) in (
        (start, zoom_from, pan_from),
        (start + duration - 1, zoom_to, pan_to),
    ):
        strip.transform.scale_x = base * zoom
        strip.transform.scale_y = base * zoom
        strip.transform.offset_x = ox
        strip.transform.offset_y = oy
        for prop in ("scale_x", "scale_y", "offset_x", "offset_y"):
            strip.transform.keyframe_insert(data_path=prop, frame=frame)


def add_text(coll, name, text, channel, start, duration, size, location,
             color=(0.96, 0.97, 1.0, 1.0), fade_in=10, fade_out=10):
    kwargs = dict(name=name, type="TEXT", channel=channel, frame_start=start, frame_end=start + duration)
    try:
        strip = coll.new_effect(**kwargs)
    except TypeError:
        strip = coll.new_effect(name, "TEXT", channel, start, start + duration)
    strip.text = text
    strip.font_size = size
    strip.color = color
    strip.align_x = "LEFT"
    strip.align_y = "CENTER"
    strip.location = location
    strip.use_shadow = True
    try:
        strip.shadow_color = (0.0, 0.0, 0.0, 0.72)
        strip.shadow_offset = (2, -2)
    except (AttributeError, TypeError):
        pass
    fade(strip, start, duration, fade_in, fade_out)
    return strip


def render_orbit(cfg):
    """Render a short camera orbit of the shipped demo scene to PNG frames."""
    blend = Path(cfg["root"]) / "dist" / "demo_scene.blend"
    if not blend.exists():
        return None
    n = int(cfg["orbit_frames"])
    tmp = Path(cfg["tmp"])
    outdir = tmp / "orbit"
    outdir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    cam = scene.camera
    if cam is None:
        return None
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(cfg["orbit_samples"])
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    # Half resolution, upscaled smoothly in the VSE: keeps CPU renders fast.
    scene.render.resolution_x = max(320, int(cfg["width"]) // 2)
    scene.render.resolution_y = max(180, int(cfg["height"]) // 2)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.frame_start = 1
    scene.frame_end = n
    target = Vector((0.0, 0.0, 1.05))
    radius = 10.1
    height = 4.5
    for i in range(n):
        angle = math.radians(-50.0 + i * (300.0 / max(1, n - 1)))
        cam.location = (radius * math.cos(angle), radius * math.sin(angle), height)
        direction = target - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        if cfg.get("keep_frames"):
            target_dir = Path(cfg["out"]) / "launch_frames"
            target_dir.mkdir(parents=True, exist_ok=True)
            frame_path = target_dir / f"orbit_{i + 1:04d}.png"
        else:
            frame_path = outdir / f"orbit_{i + 1:04d}.png"
        scene.render.filepath = str(frame_path)
        bpy.ops.render.render(write_still=True)
        if i % 12 == 0 or i == n - 1:
            print(f"[launch-video] orbit frame {i + 1}/{n}", flush=True)
    return sorted(outdir.glob("orbit_*.png")) if not cfg.get("keep_frames") else sorted(
        (Path(cfg["out"]) / "launch_frames").glob("orbit_*.png")
    )


def build_timeline(cfg, orbit_frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    w, h = int(cfg["width"]), int(cfg["height"])
    fps = int(cfg["fps"])
    total = int(cfg["total_frames"])
    coll = strips_of(scene)
    root = Path(cfg["root"])
    gold = (1.0, 0.76, 0.29, 1.0)
    mint = (0.22, 1.0, 0.69, 1.0)
    white = (0.96, 0.97, 1.0, 1.0)
    soft = (0.72, 0.77, 0.88, 1.0)

    # Channel 1: full-frame backdrop; channel 9: legibility scrim for gallery shots.
    add_image(coll, "Backdrop", cfg["backdrop"], 1, 1, total).blend_type = "ALPHA_OVER"
    scrim = add_image(coll, "Scrim", cfg["scrim"], 9, 96, 624)
    fade(scrim, 96, 624, 12, 12)

    # Crossfaded gallery / render shots (channels 2..7, each above the previous).
    shots = [
        ("VillageStreet", root / "gallery" / "abandoned-village-street.png", 96, 144),
        ("Bedroom", root / "gallery" / "abandoned-bedroom.png", 228, 144),
        ("Medieval", root / "gallery" / "medieval-village-refined.png", 444, 144),
        ("DemoRender", root / "dist" / "demo_render.png", 576, 144),
    ]
    for idx, (name, path, start, duration) in enumerate(shots):
        if not path.exists():
            continue
        strip = add_image(coll, name, path, 2 + idx, start, duration,
                          blend_alpha=[(start, 0.0), (start + 12, 1.0)])
        # Probe source dimensions with bpy.data.images without keeping the datablock.
        img = bpy.data.images.load(str(path), check_existing=False)
        size = tuple(img.size)
        bpy.data.images.remove(img)
        ken_burns(strip, size, (w, h), start, duration,
                  zoom_from=1.02 + 0.01 * (idx % 2), zoom_to=1.13,
                  pan_from=(-16.0, 8.0) if idx % 2 == 0 else (14.0, -8.0),
                  pan_to=(16.0, -8.0) if idx % 2 == 0 else (-14.0, 8.0))

    # Cycles orbit clip (channel 5).
    orbit_start = 360
    orbit_duration = int(cfg["orbit_frames"])
    if orbit_frames:
        xf = min(12, max(1, orbit_duration // 3))
        seq = add_image(coll, "CyclesOrbit", orbit_frames[0], 5, orbit_start, orbit_duration,
                        blend_alpha=[(orbit_start, 0.0), (orbit_start + xf, 1.0),
                                     (orbit_start + orbit_duration - xf, 1.0),
                                     (orbit_start + orbit_duration - 1, 0.0)])
        for frame in orbit_frames[1:]:
            seq.elements.append(frame.name)
        img = bpy.data.images.load(str(orbit_frames[0]), check_existing=False)
        size = tuple(img.size)
        bpy.data.images.remove(img)
        ken_burns(seq, size, (w, h), orbit_start, orbit_duration,
                  zoom_from=1.0, zoom_to=1.04, pan_from=(0.0, 0.0), pan_to=(0.0, 0.0))

    # Text overlays (channels 11+).
    tx = 11
    add_text(coll, "Title", "SHADEVANE", tx, 1, 96, 104, (0.075, 0.58), white, 14, 12)
    add_text(coll, "TitleSub", "Drive Blender with AI agents", tx + 1, 1, 96, 38, (0.08, 0.42), gold, 18, 12)
    add_text(coll, "TitleMeta", "33 MCP TOOLS  ·  LOCALHOST  ·  ZERO DEPENDENCIES", tx + 2, 1, 96, 22,
             (0.082, 0.29), soft, 20, 12)
    add_text(coll, "TitleVer", "v0.7.0  ·  MIT LICENSE", tx + 3, 1, 96, 18, (0.082, 0.19), mint, 22, 12)

    captions = [
        ("Cap1", "01  INSPECT & BUILD", "get_scene_info  →  create_primitive  →  add_modifier", 108, 132),
        ("Cap2", "02  PROCEDURAL WORLDS", "build_material  ·  scatter_objects  ·  set_atmosphere", 240, 132),
        ("Cap3", "03  LIVE CYCLES RENDER", "render_image  ·  render_multiview  ·  render_turntable", 372, 84),
        ("Cap4", "04  CRITIQUE & REFINE", "compare_renders  ·  validate_scene  ·  restore_checkpoint", 456, 132),
        ("Cap5", "05  NODES & SHADERS", "add_geo_nodes  ·  edit_material_nodes  ·  run_python", 588, 132),
    ]
    for idx, (name, heading, detail, start, duration) in enumerate(captions):
        add_text(coll, name + "H", heading, tx, start, duration, 42, (0.065, 0.25), white, 10, 10)
        add_text(coll, name + "D", detail, tx + 1, start, duration, 21, (0.067, 0.16),
                 gold if idx % 2 == 0 else mint, 12, 10)

    add_text(coll, "Outro", "Build worlds with words.", tx, 720, 240, 72, (0.075, 0.58), white, 14, 22)
    add_text(coll, "OutroLink", "github.com/zainabid734/shadevane", tx + 1, 720, 240, 32,
             (0.08, 0.41), gold, 18, 22)
    add_text(coll, "OutroSub", "Works from Codex, Claude & Cursor — Blender GUI optional", tx + 2,
             720, 240, 22, (0.082, 0.29), soft, 20, 22)
    add_text(coll, "OutroVer", "MIT  ·  v0.7.0  ·  Blender 3.6–5.0", tx + 3, 720, 240, 18,
             (0.082, 0.19), mint, 22, 22)

    if cfg.get("soundtrack"):
        snd = coll.new_sound(name="Soundtrack", filepath=cfg["soundtrack"], channel=30, frame_start=1)
        set_duration(snd, total)
        snd.volume = 0.85

    # Render settings (Blender 5.0 splits media_type from file_format).
    scene.frame_start = 1
    scene.frame_end = total
    scene.render.fps = fps
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except (TypeError, ValueError):
        pass
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.color_mode = "RGB"
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"

    # Poster frame (title card).
    poster = Path(cfg["out"]) / "shadevane-launch-poster.png"
    scene.frame_set(48)
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(poster)
    bpy.ops.render.render(write_still=True)
    print(f"[launch-video] poster: {poster}", flush=True)

    # Final H.264 / AAC MP4.
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    ff = scene.render.ffmpeg
    ff.format = "MPEG4"
    ff.codec = "H264"
    ff.constant_rate_factor = "HIGH"
    ff.ffmpeg_preset = "GOOD"
    ff.audio_codec = "AAC"
    ff.audio_bitrate = 192
    mp4 = Path(cfg["out"]) / "shadevane-launch-video.mp4"
    scene.render.filepath = str(mp4)
    bpy.ops.render.render(animation=True)
    print(f"[launch-video] mp4: {mp4}", flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    cfg = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    orbit_frames = render_orbit(cfg) if int(cfg["orbit_frames"]) > 0 else None
    build_timeline(cfg, orbit_frames)


if __name__ == "__main__":
    main()
