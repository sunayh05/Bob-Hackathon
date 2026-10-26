"""Push-to-talk voice APIs; no hardware, model or GUI is loaded on import."""

from .audio import SoundDeviceAudioSource
from .controller import (
    AudioSource,
    PushToTalkVoiceController,
    ResultListener,
    TextSink,
    Transcriber,
    VoiceController,
)
from .router import IntentRouter, ResultKind
from .stt import FasterWhisperTranscriber
from .typing import TextTyper

__all__ = [
    "AudioSource",
    "FasterWhisperTranscriber",
    "IntentRouter",
    "PushToTalkVoiceController",
    "ResultKind",
    "ResultListener",
    "SoundDeviceAudioSource",
    "TextSink",
    "TextTyper",
    "Transcriber",
    "VoiceController",
    "create_voice_controller",
]


def create_voice_controller(
    on_result: ResultListener,
    *,
    type_dictation: bool = True,
    wake_words: tuple[str, ...] = ("bob", "command"),
    model: str = "tiny.en",
) -> PushToTalkVoiceController:
    """Construct before gestures start; cached model required, no implicit download."""
    return PushToTalkVoiceController(
        on_result,
        audio=SoundDeviceAudioSource(),
        transcriber=FasterWhisperTranscriber(model),
        typer=TextTyper() if type_dictation else None,
        router=IntentRouter(wake_words=wake_words),
    )
