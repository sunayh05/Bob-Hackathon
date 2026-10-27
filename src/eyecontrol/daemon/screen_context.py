"""Session-local latest screen frame, refreshed only while a Bob task is active."""

import base64
import io
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Event, Lock, Thread
from time import time


def capture_screen() -> bytes:
    import pyautogui
    import Quartz

    preflight = getattr(Quartz, "CGPreflightScreenCaptureAccess", None)
    if not callable(preflight):
        raise RuntimeError("This macOS version cannot verify Screen Recording access")
    if not preflight():
        raise RuntimeError("Screen Recording access has not been granted to the launching app")
    image = pyautogui.screenshot().convert("RGB")
    image.thumbnail((1440, 900))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    return buffer.getvalue()


class ScreenContext:
    def __init__(
        self,
        capture: Callable[[], bytes] = capture_screen,
        allowed: Callable[[], bool] = lambda: True,
    ) -> None:
        self._capture, self.allowed = capture, allowed
        self._lock = Lock()
        self._frame: dict[str, object] | None = None
        self._error: str | None = None
        self._stop = Event()

    def refresh(self) -> None:
        if not self.allowed():
            raise ValueError("Screen context stopped: daemon paused or closed")
        try:
            data = self._capture()
            if not data or len(data) > 600_000:
                raise ValueError("Screen frame is empty or exceeds 600 KB")
        except (OSError, RuntimeError, ValueError) as error:
            with self._lock:
                self._error = f"Screen capture failed; check Screen Recording permission: {error}"
            raise ValueError(self._error) from error
        with self._lock:
            self._frame = {
                "image": base64.b64encode(data).decode("ascii"),
                "captured": time(),
                "mime": "image/jpeg",
            }
            self._error = None

    def snapshot(self) -> dict[str, object]:
        if not self.allowed():
            raise ValueError("Screen context unavailable while paused or closed")
        with self._lock:
            if self._error:
                raise ValueError(self._error)
            if self._frame is None:
                raise ValueError("No screen context yet; start a Bob task first")
            return dict(self._frame)

    def _work(self) -> None:
        while not self._stop.wait(2):
            try:
                self.refresh()
            except ValueError as error:
                print(f"Screen context: {error}", flush=True)
                return

    @contextmanager
    def active(self) -> Iterator[None]:
        self._stop.clear()
        self.refresh()
        thread = Thread(target=self._work, name="bob-screen-context", daemon=True)
        thread.start()
        try:
            yield
        finally:
            self._stop.set()
            thread.join()
