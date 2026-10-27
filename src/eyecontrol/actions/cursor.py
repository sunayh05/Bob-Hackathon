"""Minimal cursor interface with a lazy pyautogui implementation."""

from __future__ import annotations

from typing import Protocol


class Cursor(Protocol):
    def move_to(self, x: int, y: int) -> None: ...

    def click(self) -> None: ...

    def right_click(self) -> None: ...


class PyAutoGuiCursor:
    """Inject mouse events through pyautogui; Ctrl+C remains the emergency stop."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self._pyautogui = None
        if not dry_run:
            import pyautogui

            # Disable the corner-trigger failsafe only for this explicit opt-in runner;
            # both demo scripts retain q and Ctrl+C as reliable stop paths.
            pyautogui.FAILSAFE = False
            self._pyautogui = pyautogui

    def move_to(self, x: int, y: int) -> None:
        if not self.dry_run:
            assert self._pyautogui is not None
            self._pyautogui.moveTo(x, y)

    def click(self) -> None:
        if self.dry_run:
            print("DRY RUN click()")
        else:
            assert self._pyautogui is not None
            self._pyautogui.click()

    def right_click(self) -> None:
        if self.dry_run:
            print("DRY RUN right_click()")
        else:
            assert self._pyautogui is not None
            self._pyautogui.rightClick()

    def scroll(self, dy: int) -> None:
        if self.dry_run:
            print(f"DRY RUN scroll({dy})")
        else:
            assert self._pyautogui is not None
            self._pyautogui.scroll(dy)

    def switch_app(self) -> None:
        if self.dry_run:
            print("DRY RUN switch_app()")
        else:
            assert self._pyautogui is not None
            self._pyautogui.hotkey("command", "tab")
