"""Deterministic local routing; commands are reported, never executed here."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ResultKind = Literal["dictation", "command"]

TRACKING_COMMANDS = frozenset({"tracking on", "tracking off", "recenter tracking"})


def local_tracking_command(text: str) -> str | None:
    normalized = " ".join(text.casefold().split()).strip(" .!?,")
    normalized = re.sub(r"^(?:bob|command)[ ,:;]+", "", normalized)
    aliases = {
        "toggle on": "tracking on",
        "toggle off": "tracking off",
        "toggle tracking on": "tracking on",
        "toggle tracking off": "tracking off",
        "turn tracking on": "tracking on",
        "turn tracking off": "tracking off",
    }
    return aliases.get(normalized, normalized if normalized in TRACKING_COMMANDS else None)


@dataclass(frozen=True)
class IntentRouter:
    wake_words: tuple[str, ...] = ("bob", "command")
    direct_commands: tuple[str, ...] = ("scroll down", "scroll up", "pause", "stop listening")

    def __post_init__(self) -> None:
        if any(not word.strip() for word in (*self.wake_words, *self.direct_commands)):
            raise ValueError("Wake words and direct commands cannot be blank")

    def classify(self, text: str) -> ResultKind:
        if local_tracking_command(text) is not None:
            return "command"
        normalized = " ".join(text.strip().casefold().split())
        if normalized.rstrip(".!?") in {
            " ".join(word.casefold().split()) for word in self.direct_commands
        }:
            return "command"
        for word in self.wake_words:
            prefix = re.escape(" ".join(word.casefold().split()))
            if re.match(rf"^{prefix}(?=$|[\s,:;.!?])", normalized):
                return "command"
        return "dictation"
