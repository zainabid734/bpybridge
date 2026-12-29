#!/usr/bin/env python3
"""Build the Shadevane launch video completely headless (Blender GUI stays closed).

Pure Python stdlib + Blender's built-in sequencer and FFmpeg encoder. No PIL,
numpy, ffmpeg CLI, music assets or network access required.

    python scripts/make_launch_video.py
    python scripts/make_launch_video.py --blender "D:/Softwares/Blender-4.0/blender.exe"
    python scripts/make_launch_video.py --quick        # fast preview (lower orbit samples)

Outputs (default: dist/):
    shadevane-launch-video.mp4     1280x720 H.264/AAC showcase film
    shadevane-launch-poster.png    title-card poster frame
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLENDER_SCRIPT = ROOT / "scripts" / "launch_video_blender.py"
FPS = 24
DURATION_S = 40
TOTAL_FRAMES = FPS * DURATION_S


def find_blender(explicit=None):
    if explicit:
        return Path(explicit)
    env = os.environ.get("BLENDER_BIN")
    if env:
        return Path(env)
    candidates = [
        Path("D:/Softwares/Blender-4.0/blender.exe"),
        Path("C:/Program Files/Blender Foundation/Blender 4.0/blender.exe"),
        Path("C:/Program Files/Blender Foundation/Blender 4.2/blender.exe"),
        Path("C:/Program Files/Blender Foundation/Blender 4.5/blender.exe"),
        Path("/usr/bin/blender"),
        Path("/opt/blender/blender"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("blender")
    return Path(found) if found else None


def write_png(path, width, height, pixel_fn):
    """Write a truecolor RGBA PNG with pure stdlib (pixel_fn(x, y) -> (r,g,b,a) 0..255)."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0
        for x in range(width):
            raw.extend(pixel_fn(x, y))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def make_backdrop(path, width, height):
    """Deep navy radial backdrop with a faint warm glow."""
    def px(x, y):
        u = x / max(1, width - 1)
        v = y / max(1, height - 1)
        cx, cy = 0.50, 0.44
        d = math.hypot((u - cx) * 1.15, (v - cy) * 1.35)
        glow = math.exp(-d * d * 4.5)
        warm = math.exp(-((u - 0.84) ** 2 + (v - 0.82) ** 2) * 7.0)
        r = 8 + 18 * glow + 26 * warm
        g = 12 + 24 * glow + 16 * warm
        b = 24 + 44 * glow + 10 * warm
        return (int(min(255, r)), int(min(255, g)), int(min(255, b)), 255)
    write_png(path, width, height, px)


def make_scrim(path, width, height):
    """Left-to-bottom dark scrim so captions stay readable over gallery shots."""
    def px(x, y):
        u = x / max(1, width - 1)
        v = y / max(1, height - 1)
        left = max(0.0, 1.0 - u / 0.62) ** 1.5
        bottom = max(0.0, (v - 0.52) / 0.48) ** 1.4
        alpha = max(0.0, min(0.88, 0.74 * left + 0.48 * bottom))
        return (6, 9, 18, int(alpha * 255))
    write_png(path, width, height, px)


def make_soundtrack(path, duration_s):
    """Deterministic ambient pad + soft pentatonic chimes + transition swells (44.1 kHz stereo)."""
    rate = 44100
    total = int(rate * duration_s)
    # Am - F - C - G, one chord every 5 seconds, two bars per chord.
    chords = [
        (110.00, 164.81, 220.00, 261.63),
        (87.31, 130.81, 174.61, 220.00),
        (130.81, 164.81, 196.00, 261.63),
        (98.00, 146.83, 196.00, 246.94),
    ]
    bells = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0]
    left = bytearray()
    right = bytearray()
    for i in range(total):
        t = i / rate
        ci = int(t / 5.0) % len(chords)
        chord = chords[ci]
        local = t % 5.0
        env = min(1.0, local / 0.7) * min(1.0, (5.0 - local) / 0.9)
        pad_l = pad_r = 0.0
        for idx, freq in enumerate(chord):
            detune = 0.0025 * (idx - 1.5)
            phase = 2 * math.pi * freq * t
            tone = (math.sin(phase) + 0.28 * math.sin(2 * phase + 0.4)
                    + 0.10 * math.sin(3 * phase)) / (1.36 * len(chord))
            pad_l += tone * (1.0 + detune)
            pad_r += tone * (1.0 - detune)
        # Soft arpeggiated chimes every 0.625 s.
        step = int(t / 0.625)
        dt = t - step * 0.625
        bell_f = bells[(step * 3 + ci) % len(bells)]
        bell = math.exp(-dt * 6.5) * 0.10 * (
            math.sin(2 * math.pi * bell_f * dt) + 0.35 * math.sin(2 * math.pi * bell_f * 2.0 * dt)
        )
        # Gentle swell at each 5 s section boundary.
        swell = math.exp(-((local - 0.0) / 0.28) ** 2) * 0.015 * math.sin(2 * math.pi * 65.0 * t)
        master = min(1.0, t / 1.2) * min(1.0, (duration_s - t) / 2.2)
        l = (pad_l * env * 0.42 + bell * (0.7 if step % 2 == 0 else 1.0) + swell) * master
        r = (pad_r * env * 0.42 + bell * (1.0 if step % 2 == 0 else 0.7) + swell) * master
        left.extend(struct.pack("<h", max(-32767, min(32767, int(l * 32767)))))
        right.extend(struct.pack("<h", max(-32767, min(32767, int(r * 32767)))))
    interleaved = bytearray()
    for i in range(total):
        interleaved.extend(left[i * 2:i * 2 + 2])
        interleaved.extend(right[i * 2:i * 2 + 2])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(interleaved)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blender", help="Blender executable (auto-detected if omitted)")
    parser.add_argument("--out", default=str(ROOT / "dist"), help="output directory (default: dist/)")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--samples", type=int, default=8, help="Cycles samples for the orbit clip")
    parser.add_argument("--quick", action="store_true", help="fast preview: 6 orbit frames, 8 samples")
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument("--keep-frames", action="store_true", help="keep rendered orbit frames in out/launch_frames")
    args = parser.parse_args(argv)

    blender = find_blender(args.blender)
    if not blender or not blender.is_file():
        raise SystemExit("Blender not found. Pass --blender /path/to/blender or set BLENDER_BIN.")
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="shadevane-launch-"))
    try:
        backdrop = tmp / "backdrop.png"
        scrim = tmp / "scrim.png"
        wav = tmp / "soundtrack.wav"
        make_backdrop(backdrop, args.width, args.height)
        make_scrim(scrim, args.width, args.height)
        if not args.no_audio:
            make_soundtrack(wav, DURATION_S)

        config = {
            "root": str(ROOT),
            "out": str(out_dir),
            "tmp": str(tmp),
            "backdrop": str(backdrop),
            "scrim": str(scrim),
            "soundtrack": str(wav) if not args.no_audio else None,
            "width": args.width,
            "height": args.height,
            "fps": FPS,
            "total_frames": TOTAL_FRAMES,
            "orbit_samples": 8 if args.quick else args.samples,
            "orbit_frames": 6 if args.quick else 96,
            "keep_frames": args.keep_frames,
        }
        cfg_path = tmp / "config.json"
        cfg_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        cmd = [
            str(blender), "--background", "--factory-startup",
            "--python", str(BLENDER_SCRIPT), "--", str(cfg_path),
        ]
        print(f"Blender : {blender}")
        print(f"Output  : {out_dir / 'shadevane-launch-video.mp4'}")
        print(f"Rendering {TOTAL_FRAMES} frames ({DURATION_S}s @ {FPS} fps)...", flush=True)
        proc = subprocess.run(cmd, cwd=str(ROOT))
        if proc.returncode != 0:
            raise SystemExit(f"Blender launch video render failed (exit {proc.returncode})")
        mp4 = out_dir / "shadevane-launch-video.mp4"
        poster = out_dir / "shadevane-launch-poster.png"
        if mp4.exists():
            print(f"Done    : {mp4.name} ({mp4.stat().st_size:,} bytes)")
        if poster.exists():
            print(f"Poster  : {poster.name} ({poster.stat().st_size:,} bytes)")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
