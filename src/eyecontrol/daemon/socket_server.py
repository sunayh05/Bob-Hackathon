"""Local, owner-only newline-delimited JSON RPC over a Unix domain socket."""

import json
import os
import socket
import socketserver
from pathlib import Path
from threading import BoundedSemaphore, Thread
from typing import Any

from eyecontrol.daemon.service import DaemonService

MAX_REQUEST_BYTES = 8192


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, path: str, service: DaemonService) -> None:
        self.service = service
        self.path = path
        self.slots = BoundedSemaphore(8)
        super().__init__(path, _Handler)

    def server_bind(self) -> None:
        super().server_bind()
        os.chmod(self.path, 0o600)

    def process_request(self, request: socket.socket, client_address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request: socket.socket, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        self.connection.settimeout(2.0)
        while True:
            try:
                raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
                if not raw:
                    return
                identifier: object = None
                oversized = len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b"\n")
                try:
                    if oversized:
                        raise ValueError("request exceeds size limit or lacks newline")
                    request = json.loads(raw)
                    if not isinstance(request, dict):
                        raise ValueError("request must be a JSON object")
                    identifier = request.get("id")
                    if type(identifier) not in (int, str, type(None)):
                        identifier = None
                        raise ValueError("id must be an integer, string, or null")
                    if set(request) != {"id", "method", "params"}:
                        raise ValueError("request requires id, method, params")
                    if not isinstance(request["method"], str) or not isinstance(
                        request["params"], dict
                    ):
                        raise ValueError("method must be a string and params an object")
                    result = self.server.service.request(request["method"], request["params"])
                    reply = {"id": identifier, "result": result}
                except (ValueError, TypeError, UnicodeError, OverflowError) as error:
                    reply = {"id": identifier, "error": str(error)}
                self.wfile.write((json.dumps(reply, allow_nan=False) + "\n").encode())
                self.wfile.flush()
                if oversized:
                    return
            except (OSError, TimeoutError):
                return


class SocketServer:
    """Refuse existing paths rather than unlinking another process's socket."""

    def __init__(
        self, service: DaemonService, path: str | Path = "/tmp/handsfree-bob.sock"
    ) -> None:
        self.path = Path(path)
        if os.path.lexists(self.path):
            raise FileExistsError(
                f"Socket path exists: {self.path}; stop its owner before removing it"
            )
        self._server = _Server(str(self.path), service)
        os.chmod(self.path, 0o600)
        self._inode = self.path.stat().st_ino
        self._thread = Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="bob-socket",
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        if self._thread.is_alive():
            self._server.shutdown()
            self._thread.join(timeout=2)
        self._server.server_close()
        if self.path.exists() and self.path.stat().st_ino == self._inode:
            self.path.unlink()

    def __enter__(self) -> "SocketServer":
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
