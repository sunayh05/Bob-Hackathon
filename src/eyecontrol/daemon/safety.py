"""Focus-independent pause polling, separate from the camera thread."""

from collections.abc import Callable
from threading import Event, Thread
from time import monotonic


class SafetyHotkey:
    """Poll a supplied global key-state reader; fire once per press, even when held."""

    def __init__(
        self,
        key_down: Callable[[], bool],
        toggle: Callable[[], None],
        on_error: Callable[[], None] | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.key_down, self.toggle = key_down, toggle
        self.on_error = on_error
        self._was_down = False
        self._clock = clock
        self._released_since: float | None = None
        self._stop = Event()
        self._thread = Thread(target=self._run, name="bob-safety", daemon=True)

    def poll(self) -> None:
        down = self.key_down()
        now = self._clock()
        if down:
            self._released_since = None
            if not self._was_down:
                self._was_down = True
                self.toggle()
        elif self._was_down:
            if self._released_since is None:
                self._released_since = now
            elif now - self._released_since >= 0.15:
                self._was_down = False

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception:
                if self.on_error is not None:
                    self.on_error()
                return
            self._stop.wait(0.03)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1)
