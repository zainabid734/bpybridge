"""HTTP JSON-RPC bridge between AI agents and Blender's main thread.

Architecture
------------
* A daemon thread runs a tiny HTTP server bound to 127.0.0.1 only.
* Every ``POST /rpc`` becomes a :class:`Job` on a ``queue.Queue``.
* Blender's main thread drains that queue from a persistent
  ``bpy.app.timers`` callback (:func:`pump`) -- the only place where ``bpy``
  is ever touched.  Calling ``bpy`` from the socket thread would be unsafe.
* The HTTP handler thread blocks on ``Job.done`` until the main thread
  replies or the timeout expires.
* While the bridge is up a small discovery file (port + token + pid) is
  written to the system temp dir, so the MCP server can find Blender without
  any manual configuration.
"""

from __future__ import annotations

import atexit
import collections
import json
import os
import queue
import secrets
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.5.0"
DEFAULT_PORT = 9876
PORT_SCAN_RANGE = 20
DEFAULT_TIMEOUT = 120.0
MAX_TIMEOUT = 3600.0
MAX_BODY_BYTES = 64 * 1024 * 1024
PUMP_INTERVAL = 0.05
DISCOVERY_FILENAME = "shadevane.json"


class Job:
    """A single RPC call waiting for the main thread to execute it."""

    __slots__ = ("method", "params", "done", "response", "cancelled")

    def __init__(self, method, params):
        self.method = method
        self.params = params
        self.done = threading.Event()
        self.response = None
        self.cancelled = False


class _State:
    def __init__(self):
        self.lock = threading.RLock()
        self.server = None
        self.thread = None
        self.port = None
        self.token = None
        self.running = False
        self.started_at = None
        self.requests_served = 0
        self.last_method = None
        self.last_error = None
        self.checkpoints = collections.deque(maxlen=50)  # latest-first dicts
        self.request_history = collections.deque(maxlen=200)


_state = _State()
_jobs = queue.Queue()
_READ_ONLY_METHODS = frozenset({
    "ping", "get_scene_info", "get_viewport_screenshot", "list_checkpoints",
    "get_request_history", "render_multiview", "render_turntable", "compare_renders",
    "validate_scene",
})


# ---------------------------------------------------------------------------
# Main-thread pump
# ---------------------------------------------------------------------------

def pump():
    """Drain queued jobs on Blender's main thread.

    Registered as a persistent ``bpy.app.timers`` callback.  Timers that raise
    get unregistered by Blender, so this function must never raise.
    """
    try:
        if not _state.running:
            return None
        from . import ops

        while True:
            try:
                job = _jobs.get_nowait()
            except queue.Empty:
                break
            if job.cancelled:
                continue
            try:
                job.response = ops.execute(job.method, job.params)
            except Exception:  # noqa: BLE001 - never let a job kill the timer
                job.response = {
                    "ok": False,
                    "error": {"type": "InternalError", "message": traceback.format_exc()},
                }
            _state.requests_served += 1
            _state.last_method = job.method
            ok = bool(job.response.get("ok"))
            error = None
            if not ok:
                message = str((job.response.get("error") or {}).get("message", ""))
                error = message[:200]
                _state.last_error = f"{job.method}: {message[:300]}"
            if job.method not in _READ_ONLY_METHODS:
                _state.request_history.appendleft({
                    "method": job.method,
                    "ok": ok,
                    "timestamp": time.time(),
                    "error": error,
                })
            job.done.set()
    except Exception:  # noqa: BLE001
        _state.last_error = traceback.format_exc()
    return PUMP_INTERVAL


def _ensure_pump():
    import bpy

    if not bpy.app.timers.is_registered(pump):
        bpy.app.timers.register(pump, first_interval=PUMP_INTERVAL, persistent=True)


def _unregister_pump():
    try:
        import bpy

        if bpy.app.timers.is_registered(pump):
            bpy.app.timers.unregister(pump)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# HTTP layer (runs in a daemon thread; never touches bpy)
# ---------------------------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    # One request per connection: simple, robust, and plenty fast for local use.
    protocol_version = "HTTP/1.0"
    server_version = "Shadevane/" + VERSION
    sys_version = ""

    def log_message(self, fmt, *args):  # silence default stderr logging
        pass

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # client went away

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(
                200,
                {
                    "ok": True,
                    "service": "shadevane",
                    "version": VERSION,
                    "running": _state.running,
                    "requires_token": bool(_state.token),
                },
            )
        else:
            self._send(
                404,
                {"ok": False, "error": {"type": "NotFound", "message": "Use POST /rpc or GET /health."}},
            )

    def do_POST(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/rpc":
            self._send(
                404,
                {"ok": False, "error": {"type": "NotFound", "message": "Use POST /rpc or GET /health."}},
            )
            return

        token = _state.token
        if token:
            supplied = self.headers.get("X-Bridge-Token") or ""
            if not supplied:
                auth = self.headers.get("Authorization") or ""
                if auth.lower().startswith("bearer "):
                    supplied = auth[7:].strip()
            if not secrets.compare_digest(supplied, token):
                self._send(
                    401,
                    {
                        "ok": False,
                        "error": {
                            "type": "Unauthorized",
                            "message": (
                                "Missing or invalid bridge token. The MCP server reads it from the "
                                "discovery file automatically; for manual curl use the token from "
                                f"{discovery_path()}."
                            ),
                        },
                    },
                )
                return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send(400, {"ok": False, "error": {"type": "BadRequest", "message": "Empty request body."}})
            return
        if length > MAX_BODY_BYTES:
            self._send(413, {"ok": False, "error": {"type": "BadRequest", "message": "Request body too large."}})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"ok": False, "error": {"type": "BadRequest", "message": f"Invalid JSON: {exc}"}})
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("method"), str):
            self._send(
                400,
                {
                    "ok": False,
                    "error": {
                        "type": "BadRequest",
                        "message": 'Expected {"method": str, "params": {...}, "timeout": seconds}.',
                    },
                },
            )
            return
        method = payload["method"]
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            self._send(400, {"ok": False, "error": {"type": "BadRequest", "message": "'params' must be an object."}})
            return
        try:
            timeout = float(payload.get("timeout") or DEFAULT_TIMEOUT)
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        timeout = max(1.0, min(timeout, MAX_TIMEOUT))

        if not _state.running:
            self._send(
                503,
                {"ok": False, "error": {"type": "BridgeStopped", "message": "The bridge is shutting down."}},
            )
            return

        job = Job(method, params)
        _jobs.put(job)
        if not job.done.wait(timeout):
            job.cancelled = True
            self._send(
                504,
                {
                    "ok": False,
                    "error": {
                        "type": "Timeout",
                        "message": (
                            f"Blender did not finish '{method}' within {timeout:.0f}s. "
                            "If Blender is busy (modal dialog, long render) the work may still "
                            "complete later. Increase the timeout parameter for long operations."
                        ),
                    },
                },
            )
            return
        self._send(200, job.response)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # SO_REUSEADDR on Windows would let two servers share a port; avoid that.
    allow_reuse_address = os.name != "nt"


# ---------------------------------------------------------------------------
# Discovery file
# ---------------------------------------------------------------------------

def discovery_path():
    return os.path.join(tempfile.gettempdir(), DISCOVERY_FILENAME)


def _blender_version():
    try:
        import bpy

        return bpy.app.version_string
    except Exception:  # noqa: BLE001
        return None


def _write_discovery():
    data = {
        "service": "shadevane",
        "version": VERSION,
        "port": _state.port,
        "token": _state.token,
        "pid": os.getpid(),
        "blender_version": _blender_version(),
        "started_at": _state.started_at,
    }
    path = discovery_path()
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        if os.name != "nt":
            # The file contains the session token that grants control of Blender.
            # Restrict it to the current user on POSIX (Windows uses per-user ACLs).
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except OSError as exc:
        _state.last_error = f"Could not write discovery file: {exc}"


def _remove_discovery():
    path = discovery_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("pid") == os.getpid():
            os.remove(path)
    except Exception:  # noqa: BLE001
        pass


atexit.register(_remove_discovery)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def start_server(port=None, require_token=True, token=None):
    """Start the HTTP bridge (idempotent).  Returns the bound port."""
    with _state.lock:
        if _state.running and _state.server is not None:
            return _state.port
        base = int(port or DEFAULT_PORT)
        server = None
        last_exc = None
        for candidate in range(base, base + PORT_SCAN_RANGE):
            try:
                server = _Server(("127.0.0.1", candidate), _Handler)
                _state.port = candidate
                break
            except OSError as exc:
                last_exc = exc
        if server is None:
            raise RuntimeError(
                f"Could not bind a port in {base}-{base + PORT_SCAN_RANGE - 1} on 127.0.0.1 "
                f"({last_exc}). Change the port in the add-on preferences."
            )
        _state.server = server
        _state.token = (token or secrets.token_urlsafe(24)) if require_token else None
        _state.running = True
        _state.started_at = time.time()
        _state.last_error = None
        _state.requests_served = 0
        _state.last_method = None
        _state.thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="Shadevane",
            daemon=True,
        )
        _state.thread.start()
        _write_discovery()
        _ensure_pump()
        return _state.port


def stop_server():
    """Stop the bridge and fail any requests still waiting in the queue."""
    with _state.lock:
        was_running = _state.running or _state.server is not None
        _state.running = False
        server = _state.server
        _state.server = None
        while True:
            try:
                job = _jobs.get_nowait()
            except queue.Empty:
                break
            job.response = {
                "ok": False,
                "error": {"type": "BridgeStopped", "message": "Bridge stopped before the request ran."},
            }
            job.done.set()
        _remove_discovery()
        _state.port = None
    if server is not None:
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
    _unregister_pump()
    return was_running


def status():
    """Snapshot for the UI panel."""
    with _state.lock:
        return {
            "running": _state.running,
            "port": _state.port,
            "url": f"http://127.0.0.1:{_state.port}" if _state.port else None,
            "requests_served": _state.requests_served,
            "last_method": _state.last_method,
            "last_error": _state.last_error,
            "token_required": bool(_state.token),
            "discovery_file": discovery_path() if _state.running else None,
        }
