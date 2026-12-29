#!/usr/bin/env python3
"""Launch Blender as a headless Shadevane bridge (render-farm / CI worker).

Blender runs with ``--background``, loads the add-on into an isolated profile,
starts the HTTP JSON-RPC bridge and pumps it until the launcher is stopped.
The same discovery file (``%TEMP%/shadevane.json``) is written as by the GUI
add-on, so any MCP client (Codex, Claude, Cursor, ...) connects automatically.

Usage:
    python scripts/headless_bridge.py --blender PATH
    python scripts/headless_bridge.py --port 9876 --file scene.blend --output-dir renders/
    python scripts/headless_bridge.py --factory-startup --duration 600
    python scripts/headless_bridge.py --check                 # probe a running bridge
    python scripts/headless_bridge.py --blender PATH --smoke  # start, verify, stop

Requires Python 3.8+ (stdlib only) and any Blender 3.6-5.x binary.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_addon  # noqa: E402
import install_addon  # noqa: E402

DISCOVERY_FILENAME = "shadevane.json"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def discovery_path():
    return Path(tempfile.gettempdir()) / DISCOVERY_FILENAME


def load_discovery():
    path = discovery_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _rpc_ping(port, token, timeout=5):
    req = urllib.request.Request(
        f"http://127.0.0.1:{int(port)}/rpc",
        data=json.dumps({"method": "ping", "params": {}}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    if token:
        req.add_header("X-Bridge-Token", token)
    with _OPENER.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_bridge(port=None, wait=0.0, interval=0.25):
    """Verify a bridge answers ``ping``.  Returns (ok, detail_string)."""
    deadline = time.time() + max(0.0, wait)
    last = "no discovery file"
    while True:
        disc = load_discovery()
        if disc and disc.get("port"):
            bound = int(disc["port"])
            if port is None or bound == int(port):
                try:
                    resp = _rpc_ping(bound, disc.get("token"))
                    if resp.get("ok"):
                        result = resp.get("result") or {}
                        return True, (
                            f"port={bound} version={result.get('version', disc.get('version', '?'))} "
                            f"blender={result.get('blender_version', disc.get('blender_version', '?'))}"
                        )
                    last = f"bridge returned ok=false: {str(resp)[:200]}"
                except (urllib.error.URLError, OSError, ValueError) as exc:
                    last = f"ping failed on port {bound}: {exc}"
            else:
                last = f"discovery port {bound} != requested {port}"
        if time.time() >= deadline:
            return False, last
        time.sleep(interval)


def free_port(base):
    """Return a port in [base, base+20) that is not currently bound on loopback."""
    import socket

    for candidate in range(base, base + 20):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", candidate))
            return candidate
        except OSError:
            continue
        finally:
            sock.close()
    return base


def _cleanup_discovery(child_pid):
    """Remove a stale discovery file if it still points at our Blender process."""
    disc = load_discovery()
    if disc and disc.get("pid") == child_pid:
        try:
            discovery_path().unlink()
        except OSError:
            pass


def launch(args):
    blender = install_addon.find_blender(args.blender)
    zip_path = build_addon.build()
    if args.file and not Path(args.file).exists():
        raise SystemExit(f"Scene file not found: {args.file}")

    own_temp = args.output_dir is None
    if args.output_dir:
        out_dir = Path(args.output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(prefix="shadevane-headless-"))
    profile = out_dir / "profile"
    for sub in ("scripts", "config", "extensions"):
        (profile / sub).mkdir(parents=True, exist_ok=True)
    stop_file = out_dir / "stop"
    if stop_file.exists():
        stop_file.unlink()

    port = free_port(args.port) if args.port else 9876
    env = dict(os.environ)
    env["BLENDER_USER_SCRIPTS"] = str(profile / "scripts")
    env["BLENDER_USER_CONFIG"] = str(profile / "config")
    env["BLENDER_USER_EXTENSIONS"] = str(profile / "extensions")

    cmd = [blender, "--background"]
    if args.factory_startup:
        cmd.append("--factory-startup")
    cmd += [
        "--python", str(ROOT / "scripts" / "headless_bridge_blender.py"),
        "--", str(zip_path), str(stop_file), str(port),
        str(Path(args.file).resolve()) if args.file else "",
        str(out_dir) if args.output_dir else "",
    ]
    print(f"Blender : {blender}\nProfile : {profile}\nCommand : {' '.join(cmd)}", flush=True)

    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=env,
    )
    lines = []
    ready = threading.Event()

    def _reader():
        for line in proc.stdout:
            line = line.rstrip()
            lines.append(line)
            if len(lines) > 120:
                del lines[:-120]
            if line.startswith("SHADEVANE_HEADLESS_READY"):
                print(line, flush=True)
                ready.set()
            elif args.verbose:
                print(line, flush=True)
        ready.set()

    threading.Thread(target=_reader, daemon=True).start()

    def shutdown():
        try:
            stop_file.write_text("stop", encoding="utf-8")
        except OSError:
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        _cleanup_discovery(proc.pid)
        if own_temp:
            shutil.rmtree(out_dir, ignore_errors=True)
        else:
            try:
                stop_file.unlink()
            except OSError:
                pass

    try:
        if not ready.wait(args.startup_timeout) or not any(l.startswith("SHADEVANE_HEADLESS_READY") for l in lines):
            print("Headless bridge never became ready. Blender output:\n" + "\n".join(lines[-40:]), file=sys.stderr)
            shutdown()
            return 2

        ok, detail = check_bridge(wait=10.0)
        if not ok:
            print(f"Bridge readiness check failed: {detail}", file=sys.stderr)
            shutdown()
            return 3
        print("SHADEVANE_HEADLESS_OK " + detail, flush=True)

        if args.check or args.smoke:
            return 0

        if args.duration:
            deadline = time.time() + args.duration
            while time.time() < deadline and proc.poll() is None:
                time.sleep(0.2)
            return 0

        print("Headless bridge running; press Ctrl+C to stop.", flush=True)
        while proc.poll() is None:
            time.sleep(0.25)
        print("Blender exited early (code "
              + str(proc.returncode) + "). Output:\n" + "\n".join(lines[-40:]), file=sys.stderr)
        return proc.returncode or 1
    except KeyboardInterrupt:
        return 0
    finally:
        shutdown()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blender", default=None, help="path to blender binary (or BLENDER_EXE / PATH)")
    parser.add_argument("--port", type=int, default=9876, help="preferred bridge port (scans +19 if busy)")
    parser.add_argument("--factory-startup", dest="factory_startup", action="store_true", default=True,
                        help="launch Blender with --factory-startup (default)")
    parser.add_argument("--no-factory-startup", dest="factory_startup", action="store_false",
                        help="load the user's normal Blender startup file")
    parser.add_argument("--file", default=None, help=".blend file to open before starting the bridge")
    parser.add_argument("--output-dir", default=None,
                        help="directory for the isolated Blender profile and render output (default: temp dir)")
    parser.add_argument("--check", action="store_true", help="only check an already-running bridge via ping")
    parser.add_argument("--smoke", action="store_true", help="start the bridge, verify with --check, then stop")
    parser.add_argument("--wait", type=float, default=0.0, help="seconds to poll in --check mode")
    parser.add_argument("--startup-timeout", type=float, default=180.0, help="seconds to wait for Blender startup")
    parser.add_argument("--duration", type=float, default=0.0, help="auto-stop after N seconds (0 = run forever)")
    parser.add_argument("--verbose", action="store_true", help="relay all Blender stdout/stderr")
    args = parser.parse_args(argv)

    def _on_term(signum, frame):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            try:
                signal.signal(sig, _on_term)
            except (ValueError, OSError):
                pass

    if args.check and not any((args.blender, args.file, args.output_dir, args.smoke)):
        ok, detail = check_bridge(port=args.port if args.port != 9876 else None, wait=args.wait)
        print(("SHADEVANE_HEADLESS_OK " if ok else "SHADEVANE_HEADLESS_CHECK_FAILED ") + detail)
        return 0 if ok else 1
    return launch(args)


if __name__ == "__main__":
    sys.exit(main())
