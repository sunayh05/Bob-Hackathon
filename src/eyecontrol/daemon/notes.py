"""Explicitly requested learning notes, atomically saved outside the repository."""

import json
import os
import tempfile
from math import isfinite
from pathlib import Path
from threading import Lock
from time import time
from urllib.parse import urlsplit
from uuid import uuid4

DEFAULT_NOTES_PATH = Path.home() / ".handsfree-bob" / "notes.json"


class NotesStore:
    def __init__(self, path: Path = DEFAULT_NOTES_PATH) -> None:
        self.path = path
        self._lock = Lock()
        self._notes: list[dict[str, str | float]] = []
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list) or len(data) > 100:
                raise ValueError(f"Invalid notes file: {path}")
            for item in data:
                if not isinstance(item, dict) or set(item) != {
                    "id",
                    "title",
                    "body",
                    "source_url",
                    "created",
                }:
                    raise ValueError(f"Invalid note in {path}")
                if not all(
                    isinstance(item[key], str) for key in ("id", "title", "body", "source_url")
                ):
                    raise ValueError(f"Invalid note text in {path}")
                if type(item["created"]) not in (int, float) or not isfinite(item["created"]):
                    raise ValueError(f"Invalid note timestamp in {path}")
                if (
                    len(item["title"]) > 120
                    or len(item["body"]) > 2000
                    or len(item["source_url"]) > 1000
                ):
                    raise ValueError(f"Oversized note in {path}")
            self._notes = data

    def snapshot(self) -> list[dict[str, str | float]]:
        with self._lock:
            return [dict(note) for note in self._notes]

    def add(self, title: str, body: str, source_url: str) -> dict[str, str | float]:
        for value, maximum in ((title, 120), (body, 2000), (source_url, 1000)):
            if not isinstance(value, str) or len(value) > maximum:
                raise ValueError(f"Note field exceeds {maximum} characters or is not text")
        if not title.strip() or not body.strip():
            raise ValueError("Note title and body cannot be empty")
        if source_url:
            parts = urlsplit(source_url)
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
                raise ValueError("Note source must be HTTPS or empty")
        note: dict[str, str | float] = {
            "id": uuid4().hex,
            "title": title.strip(),
            "body": body.strip(),
            "source_url": source_url.strip(),
            "created": time(),
        }
        with self._lock:
            if len(self._notes) >= 100:
                raise ValueError("Notes limit reached (100); no existing notes were removed")
            updated = [note, *self._notes]
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor, temporary = tempfile.mkstemp(prefix=".notes-", dir=self.path.parent)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    json.dump(updated, stream, ensure_ascii=False, allow_nan=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            self._notes = updated
        return dict(note)
