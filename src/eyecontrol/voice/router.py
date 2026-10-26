"""Deterministic local routing; commands are reported, never executed here."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ResultKind = Literal["dictation", "command"]


@dataclass(frozen=True)
class IntentRouter:
    wake_words: tuple[str, ...] = ("bob", "command")
    direct_commands: tuple[str, ...] = ("scroll down", "scroll up", "pause", "stop listening")

    def __post_init__(self) -> None:
        if any(not word.strip() for word in (*self.wake_words, *self.direct_commands)):
            raise ValueError("Wake words and direct commands cannot be blank")

    def classify(self, text: str) -> ResultKind:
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
