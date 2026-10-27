"""Small newline-delimited JSON client for the local Hands-Free Bob daemon."""

import json
import os
import socket
from pathlib import Path

DEFAULT_SOCKET_PATH = Path(os.environ.get("HANDS_FREE_BOB_SOCKET", "/tmp/handsfree-bob.sock"))
SOCKET_TIMEOUT_SECONDS = 2.0
MAX_RESPONSE_BYTES = 1_048_576

type JsonObject = dict[str, object]


class DaemonError(RuntimeError):
    """An expected failure while communicating with the Hands-Free Bob daemon."""


class DaemonClient:
    def __init__(
        self,
        socket_path: Path = DEFAULT_SOCKET_PATH,
        timeout: float = SOCKET_TIMEOUT_SECONDS,
    ) -> None:
        self.socket_path = socket_path
        self.timeout = timeout

    def call(self, method: str, params: JsonObject | None = None) -> object:
        request_id = 1
        request = {
            "id": request_id,
            "method": method,
            "params": params or {},
        }
        encoded_request = (
            json.dumps(request, allow_nan=False, ensure_ascii=False).encode("utf-8") + b"\n"
        )
        if len(encoded_request) > 8192:
            raise DaemonError("Request exceeds daemon's 8192-byte limit; shorten the note/text.")

        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(self.timeout)
                connection.connect(str(self.socket_path))
                connection.sendall(encoded_request)
                response_bytes = self._read_response(connection)
        except (FileNotFoundError, ConnectionRefusedError) as error:
            raise DaemonError(
                f"The Hands-Free Bob daemon is not running at {self.socket_path}. "
                "Start it with `uv run python scripts/run_daemon.py`."
            ) from error
        except TimeoutError as error:
            raise DaemonError(
                f"The Hands-Free Bob daemon did not respond within {self.timeout:g} seconds."
            ) from error
        except OSError as error:
            raise DaemonError(
                f"Could not communicate with the Hands-Free Bob daemon "
                f"at {self.socket_path}: {error}"
            ) from error

        try:
            response = json.loads(response_bytes)
        except json.JSONDecodeError as error:
            raise DaemonError("The Hands-Free Bob daemon returned invalid JSON.") from error

        if not isinstance(response, dict):
            raise DaemonError("The Hands-Free Bob daemon returned an invalid response.")
        if type(response.get("id")) is not int or response["id"] != request_id:
            raise DaemonError("The Hands-Free Bob daemon returned a mismatched response ID.")
        if "error" in response:
            daemon_error = response["error"]
            if isinstance(daemon_error, str):
                raise DaemonError(f"The Hands-Free Bob daemon rejected the request: {daemon_error}")
            raise DaemonError("The Hands-Free Bob daemon returned an invalid error response.")
        if "result" not in response:
            raise DaemonError("The Hands-Free Bob daemon response had no result.")
        return response["result"]

    @staticmethod
    def _read_response(connection: socket.socket) -> bytes:
        response = bytearray()
        terminated = False
        while len(response) <= MAX_RESPONSE_BYTES:
            chunk = connection.recv(min(4096, MAX_RESPONSE_BYTES + 1 - len(response)))
            if not chunk:
                break
            newline = chunk.find(b"\n")
            if newline >= 0:
                response.extend(chunk[:newline])
                terminated = True
                break
            response.extend(chunk)

        if len(response) > MAX_RESPONSE_BYTES:
            raise DaemonError("The Hands-Free Bob daemon response exceeded the size limit.")
        if not terminated:
            raise DaemonError("The Hands-Free Bob daemon response was not newline-terminated.")
        if not response:
            raise DaemonError("The Hands-Free Bob daemon closed the connection without a response.")
        return bytes(response)
