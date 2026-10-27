"""Bounded in-memory task status shared with the optional local dashboard."""

from collections import deque
from threading import Lock
from time import time


class TaskActivity:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state: dict[str, object] = {
            "stage": "ready",
            "message": "Ready for a voice command or a demo task.",
            "transcript": "",
            "result": "",
            "changed_files": [],
            "tool_calls": None,
        }
        self._events: deque[dict[str, object]] = deque(maxlen=40)

    def update(self, **fields: object) -> None:
        with self._lock:
            self._state.update(
                {
                    key: value[:20000] if isinstance(value, str) else value
                    for key, value in fields.items()
                }
            )
            if "message" in fields:
                self._events.append({"time": time(), "message": str(fields["message"])[:2000]})

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {**self._state, "events": list(self._events)}

    def busy(self) -> bool:
        with self._lock:
            return self._state["stage"] in (
                "queued",
                "prompting",
                "running",
                "transcribing",
                "speaking",
            )
