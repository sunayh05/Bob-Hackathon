"""Unicode macOS typing with no clipboard mutation by default."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from importlib import import_module
from math import isfinite
from threading import Lock
from typing import Protocol, cast

type ClipboardSnapshot = tuple[tuple[tuple[str, bytes], ...], ...]


class _QuartzAPI(Protocol):
    kCGHIDEventTap: int
    kCGEventFlagMaskCommand: int

    def CGPreflightPostEventAccess(self) -> bool: ...

    def CGEventCreateKeyboardEvent(
        self, source: None, key: int, pressed: bool
    ) -> object | None: ...

    def CGEventKeyboardSetUnicodeString(self, event: object, units: int, text: str) -> None: ...

    def CGEventPost(self, tap: int, event: object) -> None: ...

    def CGEventSetFlags(self, event: object, flags: int) -> None: ...


class _PasteboardItem(Protocol):
    def types(self) -> list[str]: ...

    def dataForType_(self, kind: str) -> bytes | None: ...

    def setData_forType_(self, data: object, kind: str) -> bool: ...

    def init(self) -> _PasteboardItem: ...


class _PasteboardItemClass(Protocol):
    def alloc(self) -> _PasteboardItem: ...


class _Pasteboard(Protocol):
    def pasteboardItems(self) -> list[_PasteboardItem] | None: ...

    def clearContents(self) -> int: ...

    def setString_forType_(self, text: str, kind: str) -> bool: ...

    def changeCount(self) -> int: ...

    def writeObjects_(self, items: list[_PasteboardItem]) -> bool: ...


class _PasteboardClass(Protocol):
    def generalPasteboard(self) -> _Pasteboard: ...


class _AppKitAPI(Protocol):
    NSPasteboard: _PasteboardClass
    NSPasteboardItem: _PasteboardItemClass
    NSPasteboardTypeString: str


class _DataClass(Protocol):
    def dataWithBytes_length_(self, value: bytes, length: int) -> object: ...


class _FoundationAPI(Protocol):
    NSData: _DataClass


def _quartz() -> _QuartzAPI:
    # PyObjC loads framework symbols dynamically; protocols type this native boundary.
    return cast(_QuartzAPI, import_module("Quartz"))


def _appkit() -> _AppKitAPI:
    return cast(_AppKitAPI, import_module("AppKit"))


class UnicodeKeyboard(Protocol):
    def send_text(self, text: str) -> None: ...


class QuartzKeyboard:
    def send_text(self, text: str) -> None:
        if sys.platform != "darwin":
            raise RuntimeError("Text injection requires macOS")
        Quartz = _quartz()

        if not Quartz.CGPreflightPostEventAccess():
            raise PermissionError(
                "Enable Accessibility for the terminal/VS Code host, then restart"
            )
        # CGEvent Unicode payloads are UTF-16, not physical keyboard key codes.
        chunk = ""
        units = 0
        for character in text:
            width = len(character.encode("utf-16-le")) // 2
            if units + width > 20:
                self._post(chunk, units)
                chunk, units = "", 0
            chunk += character
            units += width
        if chunk:
            self._post(chunk, units)

    @staticmethod
    def _post(text: str, units: int) -> None:
        Quartz = _quartz()

        for pressed in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, 0, pressed)
            if event is None:
                raise RuntimeError("Could not create macOS keyboard event")
            Quartz.CGEventKeyboardSetUnicodeString(event, units, text)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


class TextTyper:
    """Daemon-compatible Unicode typer; construction does not require a display."""

    def __init__(self, keyboard: UnicodeKeyboard | None = None) -> None:
        self._keyboard = keyboard if keyboard is not None else QuartzKeyboard()
        self._lock = Lock()

    def type_text(self, text: str) -> None:
        if not text:
            return
        # Reject unpaired surrogates before posting any partial input.
        text.encode("utf-16-le")
        with self._lock:
            self._keyboard.send_text(text)


class Clipboard(Protocol):
    def snapshot(self) -> ClipboardSnapshot: ...

    def put_text(self, text: str) -> int: ...

    def version(self) -> int: ...

    def restore(self, snapshot: ClipboardSnapshot) -> None: ...


class AppKitClipboard:
    """Preserve every pasteboard item's advertised data types, not just plain text."""

    def snapshot(self) -> ClipboardSnapshot:
        AppKit = _appkit()

        board = AppKit.NSPasteboard.generalPasteboard()
        result = []
        for item in board.pasteboardItems() or ():
            values = []
            for kind in item.types():
                data = item.dataForType_(kind)
                if data is None:
                    raise RuntimeError(f"Cannot preserve clipboard type {kind}")
                values.append((str(kind), bytes(data)))
            result.append(tuple(values))
        return tuple(result)

    def put_text(self, text: str) -> int:
        AppKit = _appkit()

        board = AppKit.NSPasteboard.generalPasteboard()
        board.clearContents()
        if not board.setString_forType_(text, AppKit.NSPasteboardTypeString):
            raise RuntimeError("Could not write text to pasteboard")
        return int(board.changeCount())

    def version(self) -> int:
        AppKit = _appkit()

        return int(AppKit.NSPasteboard.generalPasteboard().changeCount())

    def restore(self, snapshot: ClipboardSnapshot) -> None:
        AppKit = _appkit()
        NSData = cast(_FoundationAPI, import_module("Foundation")).NSData

        board = AppKit.NSPasteboard.generalPasteboard()
        items = []
        for values in snapshot:
            item = AppKit.NSPasteboardItem.alloc().init()
            for kind, value in values:
                data = NSData.dataWithBytes_length_(value, len(value))
                if not item.setData_forType_(data, kind):
                    raise RuntimeError(f"Could not restore clipboard type {kind}")
            items.append(item)
        board.clearContents()
        if items and not board.writeObjects_(items):
            raise RuntimeError("Could not restore clipboard")


def paste_shortcut() -> None:
    Quartz = _quartz()

    if not Quartz.CGPreflightPostEventAccess():
        raise PermissionError("Enable Accessibility before pasting")
    for pressed in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(None, 9, pressed)
        if event is None:
            raise RuntimeError("Could not create paste keyboard event")
        Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


class ClipboardTextTyper:
    """Opt-in alternative; a target's paste completion cannot be acknowledged."""

    def __init__(
        self,
        clipboard: Clipboard,
        paste: Callable[[], None],
        *,
        wait: Callable[[float], None] = time.sleep,
        paste_delay: float = 0.3,
    ) -> None:
        if not isfinite(paste_delay) or paste_delay < 0:
            raise ValueError("paste_delay must be finite and nonnegative")
        self._clipboard = clipboard
        self._paste = paste
        self._wait = wait
        self._paste_delay = paste_delay
        self._lock = Lock()

    def type_text(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            snapshot = self._clipboard.snapshot()
            version: int | None = None
            try:
                version = self._clipboard.put_text(text)
                self._paste()
                self._wait(self._paste_delay)
            finally:
                if version is None or self._clipboard.version() == version:
                    self._clipboard.restore(snapshot)
