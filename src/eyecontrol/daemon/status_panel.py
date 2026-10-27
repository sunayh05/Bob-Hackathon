"""Native, non-activating macOS HUD; AppKit is imported only on the GUI thread."""

from typing import Any


def panel_content(state: dict[str, Any], task: dict[str, object]) -> dict[str, str]:
    paused = bool(state.get("paused"))
    approval = bool(state.get("approval_pending"))
    stage = str(task.get("stage", "ready"))
    if paused:
        title, hint = (
            "Paused",
            (f"{state.get('pause_reason') or 'Pause requested'}. F8 or P resumes."),
        )
    elif approval:
        title, hint = "Your approval", "Review the request. Blink 1s to approve; hold 3s to cancel."
    elif state.get("mode") == "listening":
        title, hint = "Listening", "Speak now. Blink 2s or press V to finish."
    elif stage in ("running", "transcribing", "prompting", "queued", "speaking"):
        title = {
            "running": "Bob is working",
            "transcribing": "Transcribing",
            "prompting": "Preparing approval",
            "queued": "Task queued",
            "speaking": "Reading the result",
        }[stage]
        hint = "Cursor and mouth clicks are locked while this operation runs."
    elif not state.get("tracking_enabled", state.get("gaze_enabled", False)):
        title, hint = "Tracking off", 'Blink 2s and say "tracking on" to return.'
    elif state.get("tracking_mode") == "head" and not state.get("head_ready"):
        title, hint = "Find your neutral", "Face forward and hold still for one second."
    else:
        title, hint = "Ready when you are", "Turn to steer. Open then close your mouth to click."
    return {
        "title": title,
        "hint": hint,
        "tracking": (
            f"{str(state.get('tracking_mode', 'head')).upper()}  /  "
            f"{'ON' if state.get('tracking_enabled', state.get('gaze_enabled')) else 'OFF'}"
            f"{'  /  DRY RUN' if state.get('dry_run') else ''}"
        ),
        "command": str(
            state.get("last_error")
            or (state.get("pause_reason") if paused else None)
            or (
                f"{state.get('last_command', 'Ready')}  /  "
                f"{task.get('message', 'Ready for your next command')}"
            )
        )[:220],
        "transcript": str(task.get("transcript") or "Your next spoken request will appear here.")[
            :320
        ],
        "result": str(task.get("result") or "Results appear here when Bob returns.")[:360],
    }


class StatusPanel:
    """Floating across Spaces, never steals keyboard focus or intercepts mouse input."""

    def __init__(self) -> None:
        import AppKit
        import Foundation
        import Quartz

        self.ui: Any = AppKit
        self.foundation: Any = Foundation
        ui = self.ui
        quartz: Any = Quartz
        ui.NSApplication.sharedApplication()
        width, height = 368, 610
        screen = ui.NSScreen.mainScreen().visibleFrame()
        rect = ui.NSMakeRect(
            screen.origin.x + screen.size.width - width - 18,
            screen.origin.y + screen.size.height - height - 18,
            width,
            height,
        )
        self.panel = ui.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect,
            ui.NSWindowStyleMaskBorderless | ui.NSWindowStyleMaskNonactivatingPanel,
            ui.NSBackingStoreBuffered,
            False,
        )
        self.panel.setLevel_(ui.NSFloatingWindowLevel)
        self.panel.setFloatingPanel_(True)
        self.panel.setCollectionBehavior_(
            ui.NSWindowCollectionBehaviorCanJoinAllSpaces
            | ui.NSWindowCollectionBehaviorFullScreenAuxiliary
            | ui.NSWindowCollectionBehaviorStationary
        )
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(ui.NSColor.clearColor())
        self.panel.setHasShadow_(True)
        self.panel.setIgnoresMouseEvents_(True)
        self.panel.setReleasedWhenClosed_(False)
        root = ui.NSView.alloc().initWithFrame_(ui.NSMakeRect(0, 0, width, height))
        root.setWantsLayer_(True)
        root.layer().setCornerRadius_(22)
        root.layer().setBackgroundColor_(quartz.CGColorCreateGenericRGB(0.055, 0.075, 0.12, 0.97))
        root.layer().setBorderWidth_(1)
        root.layer().setBorderColor_(quartz.CGColorCreateGenericRGB(0.23, 0.31, 0.43, 1))
        self.panel.setContentView_(root)
        self.labels: dict[str, Any] = {}
        self._label(root, "brand", "HANDS-FREE  /  BOB", 24, 566, 320, 22, 12, True, True)
        self._label(root, "title", "", 62, 521, 282, 38, 23, True)
        self._label(root, "tracking", "", 24, 493, 320, 24, 11, True, True)
        self._label(root, "hint", "", 24, 436, 320, 50, 13)
        self._label(root, "command_heading", "LIVE STATUS", 50, 407, 294, 18, 10, True, True)
        self._label(root, "command", "", 24, 348, 320, 57, 13)
        self._label(root, "transcript_heading", "YOU SAID", 50, 321, 294, 18, 10, True, True)
        self._label(root, "transcript", "", 24, 248, 320, 70, 14)
        self._label(root, "result_heading", "BOB'S RESPONSE", 50, 221, 294, 18, 10, True, True)
        self._label(root, "result", "", 24, 148, 320, 70, 12)
        self._label(root, "notes_heading", "SAVED NOTES", 50, 117, 294, 18, 10, True, True)
        self._label(root, "notes", 'Say "save notes" in your request.', 24, 26, 320, 86, 12)
        self.status_icon = self._icon(root, "cursorarrow.motionlines", 24, 527, 28)
        self._icon(root, "waveform.path", 24, 407, 18)
        self._icon(root, "mic.fill", 24, 321, 18)
        self._icon(root, "bubble.left.and.bubble.right.fill", 24, 221, 18)
        self._icon(root, "note.text", 24, 117, 18)
        self.panel.orderFrontRegardless()
        self._previous: dict[str, str] = {}

    def _icon(self, root: Any, symbol: str, x: int, y: int, size: int) -> Any:
        image = self.ui.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, symbol)
        if image is None:
            raise RuntimeError(f"macOS system icon unavailable: {symbol}")
        view = self.ui.NSImageView.alloc().initWithFrame_(self.ui.NSMakeRect(x, y, size, size))
        view.setImage_(image)
        view.setContentTintColor_(self._color(0.40, 0.88, 0.79))
        root.addSubview_(view)
        return view

    def _color(self, red: float, green: float, blue: float, alpha: float = 1) -> Any:
        return self.ui.NSColor.colorWithCalibratedRed_green_blue_alpha_(red, green, blue, alpha)

    def _label(
        self,
        root: Any,
        key: str,
        text: str,
        x: int,
        y: int,
        width: int,
        height: int,
        size: int,
        bold: bool = False,
        accent: bool = False,
    ) -> None:
        ui = self.ui
        label = ui.NSTextField.wrappingLabelWithString_(text)
        label.setFrame_(ui.NSMakeRect(x, y, width, height))
        label.setFont_(
            ui.NSFont.systemFontOfSize_weight_(
                size, ui.NSFontWeightSemibold if bold else ui.NSFontWeightRegular
            )
        )
        label.setTextColor_(
            self._color(0.40, 0.88, 0.79) if accent else self._color(0.89, 0.93, 0.99)
        )
        label.setMaximumNumberOfLines_(max(1, height // (size + 3)))
        root.addSubview_(label)
        self.labels[key] = label

    def update(
        self,
        state: dict[str, Any],
        task: dict[str, object],
        notes: list[dict[str, str | float]] | None = None,
    ) -> None:
        content = panel_content(state, task)
        for key, value in content.items():
            if self._previous.get(key) != value:
                self.labels[key].setStringValue_(value)
        if state.get("paused") or state.get("last_error"):
            color = self._color(1.0, 0.58, 0.60)
        elif state.get("approval_pending"):
            color = self._color(1.0, 0.81, 0.40)
        else:
            color = self._color(0.40, 0.88, 0.79)
        self.labels["tracking"].setTextColor_(color)
        symbol = (
            "pause.circle.fill"
            if state.get("paused")
            else "checkmark.shield.fill"
            if state.get("approval_pending")
            else "mic.fill"
            if state.get("mode") == "listening"
            else "gearshape.2.fill"
            if task.get("stage") in ("running", "transcribing")
            else "cursorarrow.motionlines"
        )
        self.status_icon.setImage_(
            self.ui.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, symbol)
        )
        self.status_icon.setContentTintColor_(color)
        latest = notes[0] if notes else None
        self.labels["notes"].setStringValue_(
            f"{latest['title']}\n{str(latest['body'])[:180]}"
            if latest
            else "No saved notes yet. Ask Bob to explain a webpage and save learning notes."
        )
        self.labels["notes_heading"].setStringValue_(f"SAVED NOTES  /  {len(notes or [])}")
        self._previous = content
        foundation = self.foundation
        foundation.NSRunLoop.currentRunLoop().runUntilDate_(
            foundation.NSDate.dateWithTimeIntervalSinceNow_(0.001)
        )

    def close(self) -> None:
        self.panel.orderOut_(None)
        self.panel.close()
