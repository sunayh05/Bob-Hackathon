"""Loopback-only dashboard with token-authenticated status and preset controls."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit

from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.service import DaemonService

TASKS = {
    "explain": "Read demo/sorter.py and explain its behavior and edge cases. Do not edit files.",
    "tests": (
        "Use file-editing tools to add missing tests for demo/sorter.py in the existing demo "
        "test file, or create demo/test_sorter.py if none exists. Cover negative values and "
        "input preservation. Use absolute paths when required. Read back the changes. "
        "Do not modify the implementation. Report any blocked edit honestly."
    ),
    "review": (
        "Read the Python files in demo/. Summarize what they do, identify missing test cases, "
        "and propose one next step. Do not edit files."
    ),
}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(
        self, service: DaemonService, activity: TaskActivity, port: int, voice: bool
    ) -> None:
        self.service, self.activity, self.voice_enabled = service, activity, voice
        self.token = secrets.token_urlsafe(32)
        self.control_lock = Lock()
        super().__init__(("127.0.0.1", port), _Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def setup(self) -> None:
        self.request.settimeout(3)
        super().setup()

    def log_message(self, format: str, *args: object) -> None:
        # Access paths must not log authentication tokens or task text.
        return

    def _reply(self, status: int, data: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        return (
            self.headers.get("Host") == urlsplit(self.server.origin).netloc
            and self.headers.get("Origin", self.server.origin) == self.server.origin
            and secrets.compare_digest(self.headers.get("X-Dashboard-Token", ""), self.server.token)
        )

    def do_GET(self) -> None:
        if self.path == "/api/state":
            if not self._authorized():
                self._reply(403, b'{"error":"Dashboard authentication required"}')
                return
            data = {
                "daemon": self.server.service.snapshot(),
                "task": self.server.activity.snapshot(),
                "voice_enabled": self.server.voice_enabled,
                "notes": self.server.service.notes.snapshot() if self.server.service.notes else [],
            }
            self._reply(200, json.dumps(data, allow_nan=False).encode())
            return
        assets = {
            "/": ("dashboard.html", "text/html; charset=utf-8"),
            "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
            "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
        }
        asset = assets.get(self.path)
        if asset is None:
            self._reply(404, b'{"error":"Not found"}')
            return
        name, kind = asset
        self._reply(200, Path(__file__).with_name(name).read_bytes(), kind)

    def do_POST(self) -> None:
        if self.path != "/api/control" or not self._authorized():
            self._reply(403, b'{"error":"Dashboard authentication required"}')
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid request size")
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict) or set(request) != {"action"}:
                raise ValueError("expected an action")
            action = request["action"]
            if not isinstance(action, str):
                raise ValueError("action must be text")
            with self.server.control_lock:
                stage = self.server.activity.snapshot()["stage"]
                if action == "pause":
                    self.server.service.request("pause", {})
                elif action in ("tracking_on", "tracking_off", "recenter_tracking"):
                    if action != "tracking_off" and stage in (
                        "running",
                        "transcribing",
                        "prompting",
                        "queued",
                        "speaking",
                    ):
                        raise ValueError("wait for the active operation to finish")
                    self.server.service.tracking_control(action.replace("_", " "))
                elif action == "resume":
                    if stage in ("running", "transcribing", "prompting", "queued", "speaking"):
                        raise ValueError("wait for the active operation to finish")
                    self.server.service.request("resume", {})
                else:
                    if not self.server.voice_enabled:
                        raise ValueError("restart the daemon with --enable-voice")
                    if stage in ("running", "transcribing", "prompting", "queued", "speaking"):
                        raise ValueError("wait for the active operation to finish")
                    if action == "record":
                        if self.server.service.snapshot()["approval_pending"]:
                            raise ValueError("approve or pause to cancel the pending task first")
                        self.server.service.toggle_listening()
                    elif action in TASKS:
                        self.server.service.queue_command(TASKS[action])
                    else:
                        raise ValueError("unknown control; approval requires a deliberate blink")
        except (ValueError, TypeError, UnicodeError) as error:
            self._reply(400, json.dumps({"error": str(error)}).encode())
            return
        self._reply(200, b'{"ok":true}')


class DashboardServer:
    def __init__(
        self,
        service: DaemonService,
        activity: TaskActivity,
        port: int = 8765,
        *,
        voice_enabled: bool = False,
    ) -> None:
        self._server = _Server(service, activity, port, voice_enabled)
        self._thread = Thread(target=self._server.serve_forever, daemon=True, name="bob-dashboard")

    @property
    def url(self) -> str:
        return f"{self._server.origin}/#{self._server.token}"

    def __enter__(self) -> "DashboardServer":
        self._thread.start()
        print(f"Dashboard (local only): {self.url}", flush=True)
        return self

    def __exit__(self, *_: object) -> None:
        if self._thread.is_alive():
            self._server.shutdown()
            self._thread.join(timeout=2)
        self._server.server_close()
