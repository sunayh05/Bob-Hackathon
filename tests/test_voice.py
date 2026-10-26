from __future__ import annotations

import sys
from unittest.mock import Mock

import numpy as np
import pytest

from eyecontrol.voice import IntentRouter, PushToTalkVoiceController, TextTyper, VoiceController
from eyecontrol.voice.audio import SoundDeviceAudioSource
from eyecontrol.voice.controller import AudioSamples
from eyecontrol.voice.stt import FasterWhisperTranscriber
from eyecontrol.voice.typing import ClipboardSnapshot, ClipboardTextTyper, QuartzKeyboard


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Bob, write tests", "command"),
        ("  BOB: write tests ", "command"),
        ("command write tests", "command"),
        ("bob", "command"),
        ("scroll down.", "command"),
        (" SCROLL   UP! ", "command"),
        ("pause", "command"),
        ("stop listening!", "command"),
        ("Bobcat is asleep", "dictation"),
        ("commandment", "dictation"),
        ("I told Bob to pause", "dictation"),
        ("scroll down the page please", "dictation"),
        ("Hello, café — it's £5! 👋", "dictation"),
        ("", "dictation"),
    ],
)
def test_router(text: str, kind: str) -> None:
    assert IntentRouter().classify(text) == kind


def test_router_configuration_is_literal_and_nonempty() -> None:
    router = IntentRouter(wake_words=("hey bob", "a+b"), direct_commands=("go",))
    assert router.classify("hey bob, do it") == "command"
    assert router.classify("a+b: do it") == "command"
    assert router.classify("ab: do it") == "dictation"
    assert router.classify("Bob, do it") == "dictation"
    assert router.classify("GO!") == "command"
    with pytest.raises(ValueError, match="blank"):
        IntentRouter(wake_words=("",))


class FakeAudio:
    def __init__(self) -> None:
        self.starts = 0
        self.stops = 0
        self.cancels = 0
        self.samples = np.array([0.1, 0.2, -0.1], dtype=np.float32)

    def start(self) -> None:
        self.starts += 1

    def stop(self) -> AudioSamples:
        self.stops += 1
        return self.samples

    def cancel(self) -> None:
        self.cancels += 1


def test_controller_dictates_once_and_restarts() -> None:
    audio = FakeAudio()
    transcriber = Mock()
    transcriber.transcribe.return_value = "  café, £5!  "
    typer, result = Mock(), Mock()
    controller: VoiceController = PushToTalkVoiceController(
        result, audio=audio, transcriber=transcriber, typer=typer
    )
    controller.stop()
    controller.start()
    controller.start()
    assert audio.starts == 1
    assert not transcriber.transcribe.called
    controller.stop()
    controller.stop()
    assert audio.stops == 1
    assert transcriber.transcribe.call_args.args[0] is audio.samples
    typer.type_text.assert_called_once_with("café, £5!")
    result.assert_called_once_with("café, £5!", "dictation")
    controller.start()
    controller.stop()
    assert result.call_count == 2


def test_command_is_reported_unchanged_but_never_typed() -> None:
    transcriber, typer, result = Mock(), Mock(), Mock()
    transcriber.transcribe.return_value = "Bob, add tests."
    controller = PushToTalkVoiceController(
        result, audio=FakeAudio(), transcriber=transcriber, typer=typer
    )
    controller.start()
    controller.stop()
    typer.type_text.assert_not_called()
    result.assert_called_once_with("Bob, add tests.", "command")


def test_cancel_discards_capture_without_transcription_or_typing() -> None:
    audio, transcriber, typer, result = FakeAudio(), Mock(), Mock(), Mock()
    controller = PushToTalkVoiceController(
        result, audio=audio, transcriber=transcriber, typer=typer
    )
    controller.start()
    controller.cancel()
    controller.cancel()
    assert audio.cancels == 1
    transcriber.transcribe.assert_not_called()
    typer.type_text.assert_not_called()
    result.assert_not_called()


@pytest.mark.parametrize("empty_audio", [True, False])
def test_voice_status_reports_why_no_result_was_emitted(empty_audio: bool) -> None:
    audio = FakeAudio()
    if empty_audio:
        audio.samples = np.empty(0, dtype=np.float32)
    transcriber, result = Mock(), Mock()
    transcriber.transcribe.return_value = ""
    messages: list[str] = []
    controller = PushToTalkVoiceController(
        result, audio=audio, transcriber=transcriber, on_status=messages.append
    )
    controller.start()
    controller.stop()
    assert messages[0].startswith("Microphone recording")
    assert messages[-1].startswith("No audio captured" if empty_audio else "No speech recognized")
    result.assert_not_called()


def test_capture_diagnostics_report_duration_and_quiet_input() -> None:
    audio = FakeAudio()
    audio.samples = np.zeros(8000, dtype=np.float32)
    transcriber = Mock()
    transcriber.transcribe.return_value = ""
    messages: list[str] = []
    controller = PushToTalkVoiceController(
        Mock(), audio=audio, transcriber=transcriber, on_status=messages.append
    )
    controller.start()
    controller.stop()
    assert "Captured 0.50s; peak 0.0000, RMS 0.0000." in messages
    assert any(message.startswith("Short recording") for message in messages)
    assert any(message.startswith("Input below recognition threshold") for message in messages)


@pytest.mark.parametrize("empty_audio", [True, False])
def test_empty_results_are_not_emitted(empty_audio: bool) -> None:
    audio = FakeAudio()
    if empty_audio:
        audio.samples = np.empty(0, dtype=np.float32)
    transcriber, result = Mock(), Mock()
    transcriber.transcribe.return_value = " \n"
    controller = PushToTalkVoiceController(result, audio=audio, transcriber=transcriber)
    controller.start()
    controller.stop()
    result.assert_not_called()
    assert transcriber.transcribe.call_count == (0 if empty_audio else 1)


@pytest.mark.parametrize("failure", ["capture", "transcription", "typing", "listener"])
def test_errors_propagate_and_next_utterance_can_start(failure: str) -> None:
    audio, transcriber, typer, result = Mock(), Mock(), Mock(), Mock()
    audio.stop.return_value = np.ones(10, dtype=np.float32)
    transcriber.transcribe.return_value = "hello"
    failing = {
        "capture": audio.stop,
        "transcription": transcriber.transcribe,
        "typing": typer.type_text,
        "listener": result,
    }[failure]
    failing.side_effect = RuntimeError(failure)
    controller = PushToTalkVoiceController(
        result, audio=audio, transcriber=transcriber, typer=typer
    )
    controller.start()
    with pytest.raises(RuntimeError, match=failure):
        controller.stop()
    if failure != "listener":
        result.assert_not_called()
    failing.side_effect = None
    controller.start()
    controller.stop()
    assert audio.start.call_count == 2


def test_failed_start_can_retry() -> None:
    audio = Mock()
    audio.start.side_effect = RuntimeError("permission")
    controller = PushToTalkVoiceController(Mock(), audio=audio, transcriber=Mock())
    with pytest.raises(RuntimeError, match="permission"):
        controller.start()
    controller.stop()
    audio.stop.assert_not_called()
    audio.start.side_effect = None
    controller.start()
    assert audio.start.call_count == 2


class FakeClipboard:
    def __init__(self) -> None:
        self.data: ClipboardSnapshot = ((("text/plain", b"old"), ("image/png", b"image")),)
        self.count = 0

    def snapshot(self) -> ClipboardSnapshot:
        return self.data

    def put_text(self, text: str) -> int:
        self.data = ((("text/plain", text.encode()),),)
        self.count += 1
        return self.count

    def version(self) -> int:
        return self.count

    def restore(self, snapshot: ClipboardSnapshot) -> None:
        self.data = snapshot
        self.count += 1


def test_clipboard_restores_all_formats_after_paste() -> None:
    clipboard = FakeClipboard()
    before = clipboard.data
    pasted = []
    typer = ClipboardTextTyper(
        clipboard, lambda: pasted.append(clipboard.data), wait=lambda delay: None
    )
    typer.type_text("café £5 👋")
    assert pasted == [((("text/plain", "café £5 👋".encode()),),)]
    assert clipboard.data == before


@pytest.mark.parametrize("stage", ["write", "paste", "wait"])
def test_clipboard_restored_on_failure(stage: str) -> None:
    clipboard = FakeClipboard()
    before = clipboard.data
    wrapped = Mock(wraps=clipboard)
    paste, wait = Mock(), Mock()
    if stage == "write":

        def fail_write(text: str) -> int:
            clipboard.put_text(text)
            raise RuntimeError("write")

        wrapped.put_text.side_effect = fail_write
    else:
        (paste if stage == "paste" else wait).side_effect = RuntimeError(stage)
    with pytest.raises(RuntimeError, match=stage):
        ClipboardTextTyper(wrapped, paste, wait=wait).type_text("hello")
    assert clipboard.data == before


def test_clipboard_does_not_overwrite_concurrent_user_copy() -> None:
    clipboard = FakeClipboard()
    typer = ClipboardTextTyper(
        clipboard, lambda: clipboard.put_text("new user copy"), wait=lambda delay: None
    )
    typer.type_text("dictation")
    assert clipboard.data == ((("text/plain", b"new user copy"),),)


def test_unicode_typer_preserves_text_and_rejects_surrogates() -> None:
    keyboard = Mock()
    typer = TextTyper(keyboard)
    typer.type_text("café — £5!\n👋")
    keyboard.send_text.assert_called_once_with("café — £5!\n👋")
    typer.type_text("")
    with pytest.raises(UnicodeEncodeError):
        typer.type_text("\ud800")
    assert keyboard.send_text.call_count == 1


def test_quartz_chunking_uses_utf16_without_splitting_emoji(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quartz = Mock()
    quartz.CGPreflightPostEventAccess.return_value = True
    monkeypatch.setattr("eyecontrol.voice.typing._quartz", lambda: quartz)
    monkeypatch.setattr("eyecontrol.voice.typing.sys.platform", "darwin")
    QuartzKeyboard().send_text("a" * 19 + "👋" + "é")
    calls = quartz.CGEventKeyboardSetUnicodeString.call_args_list
    assert [(call.args[1], call.args[2]) for call in calls] == [
        (19, "a" * 19),
        (19, "a" * 19),
        (3, "👋é"),
        (3, "👋é"),
    ]


def test_quartz_checks_permission_before_posting(monkeypatch: pytest.MonkeyPatch) -> None:
    quartz = Mock()
    quartz.CGPreflightPostEventAccess.return_value = False
    monkeypatch.setattr("eyecontrol.voice.typing._quartz", lambda: quartz)
    monkeypatch.setattr("eyecontrol.voice.typing.sys.platform", "darwin")
    with pytest.raises(PermissionError, match="Accessibility"):
        QuartzKeyboard().send_text("hello")
    quartz.CGEventPost.assert_not_called()


def test_capture_is_16k_mono_and_copies_reused_buffers(monkeypatch: pytest.MonkeyPatch) -> None:
    sd = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    source = SoundDeviceAudioSource()
    source.start()
    kwargs = sd.InputStream.call_args.kwargs
    assert (kwargs["samplerate"], kwargs["channels"], kwargs["dtype"]) == (16000, 1, "float32")
    buffer = np.array([[0.1], [0.2]], dtype=np.float32)
    kwargs["callback"](buffer, 2, None, False)
    buffer[:] = 0
    np.testing.assert_array_equal(source.stop(), np.array([0.1, 0.2], dtype=np.float32))
    sd.InputStream.return_value.stop.assert_called_once()
    sd.InputStream.return_value.close.assert_called_once()
    assert source.stop().size == 0


def test_capture_status_distinguishes_no_samples_audio_and_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sd = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    source = SoundDeviceAudioSource()
    source.start()
    assert "no microphone samples arriving" in source.capture_status()
    callback = sd.InputStream.call_args.kwargs["callback"]
    callback(np.full((1600, 1), 0.25, dtype=np.float32), 1600, None, False)
    assert "0.1s received; recent peak 0.2500" in source.capture_status()
    callback(np.zeros((10, 1), dtype=np.float32), 10, None, "input overflow")
    assert "Capture error" in source.capture_status()
    source.cancel()


@pytest.mark.parametrize("finish", ["stop", "cancel"])
def test_capture_monitor_is_cleaned_up(monkeypatch: pytest.MonkeyPatch, finish: str) -> None:
    sd = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    source = SoundDeviceAudioSource(on_status=Mock())
    source.start()
    monitor = source._monitor
    assert monitor is not None and monitor.is_alive()
    getattr(source, finish)()
    assert not monitor.is_alive()
    assert source._monitor is None


def test_transcript_is_reported_before_dictation_typing_failure() -> None:
    transcriber, typer, result, transcript = Mock(), Mock(), Mock(), Mock()
    transcriber.transcribe.return_value = "test dictation"
    typer.type_text.side_effect = RuntimeError("typing failed")
    controller = PushToTalkVoiceController(
        result,
        audio=FakeAudio(),
        transcriber=transcriber,
        typer=typer,
        on_transcript=transcript,
    )
    controller.start()
    with pytest.raises(RuntimeError, match="typing failed"):
        controller.stop()
    transcript.assert_called_once_with("test dictation", "dictation")
    result.assert_not_called()


@pytest.mark.parametrize("overflow", [True, False])
def test_capture_errors_do_not_transcribe_partial_audio(
    monkeypatch: pytest.MonkeyPatch, overflow: bool
) -> None:
    sd = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    source = SoundDeviceAudioSource(max_seconds=0.001)
    source.start()
    callback = sd.InputStream.call_args.kwargs["callback"]
    callback(np.ones((17, 1), dtype=np.float32), 17 if overflow else 1, None, not overflow)
    with pytest.raises(RuntimeError, match="capture|limit"):
        source.stop()
    sd.InputStream.return_value.close.assert_called_once()


def test_model_is_offline_and_silence_does_not_hallucinate(monkeypatch: pytest.MonkeyPatch) -> None:
    whisper = Mock()
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)
    transcriber = FasterWhisperTranscriber()
    assert whisper.WhisperModel.call_args.kwargs["local_files_only"] is True
    assert whisper.WhisperModel.call_args.kwargs["compute_type"] == "int8"
    assert transcriber.transcribe(np.zeros(16000, dtype=np.float32)) == ""
    whisper.WhisperModel.return_value.transcribe.assert_not_called()
    with pytest.raises(ValueError, match="finite mono"):
        transcriber.transcribe(np.array([np.nan], dtype=np.float32))


def test_model_consumes_lazy_segments(monkeypatch: pytest.MonkeyPatch) -> None:
    whisper = Mock()
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)
    whisper.WhisperModel.return_value.transcribe.return_value = (
        iter([Mock(text=" hello"), Mock(text=" world.")]),
        None,
    )
    assert FasterWhisperTranscriber().transcribe(np.ones(1000, dtype=np.float32)) == "hello world."


@pytest.mark.parametrize("stage", ["start", "stop", "close"])
def test_capture_releases_samples_on_stream_errors(
    monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    sd = Mock()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    source = SoundDeviceAudioSource()
    if stage == "start":
        sd.InputStream.return_value.start.side_effect = RuntimeError(stage)
        with pytest.raises(RuntimeError, match=stage):
            source.start()
    else:
        source.start()
        sd.InputStream.call_args.kwargs["callback"](
            np.ones((10, 1), dtype=np.float32), 10, None, False
        )
        getattr(sd.InputStream.return_value, stage).side_effect = RuntimeError(stage)
        with pytest.raises(RuntimeError, match=stage):
            source.stop()
    assert source._chunks == []
    assert source.stop().size == 0
    sd.InputStream.return_value.close.assert_called_once()


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), -1, 0])
def test_capture_rejects_invalid_limit(duration: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        SoundDeviceAudioSource(max_seconds=duration)
