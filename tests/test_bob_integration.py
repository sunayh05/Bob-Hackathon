import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.voice.bob import (
    MAX_SPEECH_CHARACTERS,
    MAX_SPEECH_WORDS,
    SPEECH_RATE,
    BobApproval,
    BobCommandError,
    BobCommandRunner,
    BobVoiceController,
    SpeechPlaybackError,
    _result_summary,
    say,
)


def test_speech_is_short_and_uses_explicit_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    say("a " * 1000)
    arguments = run.call_args.args[0]
    assert arguments[:3] == ["say", "-r", str(SPEECH_RATE)]
    assert len(arguments[3]) <= MAX_SPEECH_CHARACTERS
    assert len(arguments[3].split()) <= MAX_SPEECH_WORDS
    assert run.call_args.kwargs["timeout"] == 30


def test_speech_timeout_is_distinct_from_bob_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=subprocess.TimeoutExpired("say", 30)))
    with pytest.raises(SpeechPlaybackError, match="speech playback timed out"):
        say("Done")


def test_successful_bob_is_not_reported_failed_when_speech_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_bob(tmp_path, monkeypatch, bob_result("Added tests."))
    speak = Mock(side_effect=SpeechPlaybackError("macOS speech playback timed out."))
    approval = BobApproval(BobCommandRunner(tmp_path, speak=speak), speak=lambda text: None)
    approval.request("Add tests")
    assert approval.confirm()
    output = capsys.readouterr().out
    assert "Bob Shell exited successfully, but speech playback failed" in output
    assert "Bob returned a result." in output
    assert "Bob failed:" not in output
    assert not approval.confirm()
    speak.assert_called_once_with("Added tests.")


def fake_bob(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    executable = bin_dir / "bob"
    executable.write_text(f"#!{sys.executable}\n{code}\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return executable


def bob_result(message: str) -> str:
    return (
        f"print({json.dumps({'type': 'result', 'status': 'success', 'last_message': message})!r})"
    )


def test_runner_uses_supported_bob_run_args_and_speaks_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "argv.json"
    monkeypatch.setenv("BOB_CAPTURE", str(capture))
    command_text = "Bob, add tests; don't run this shell syntax"
    fake_bob(
        tmp_path,
        monkeypatch,
        "import json, os, sys\n"
        "with open(os.environ['BOB_CAPTURE'], 'w') as f:\n"
        "    json.dump({'argv': sys.argv[1:], 'cwd': os.getcwd()}, f)\n"
        + bob_result("Added focused tests."),
    )
    spoken: list[str] = []
    runner = BobCommandRunner(tmp_path, speak=spoken.append)

    assert runner.run(command_text, approved=True) == "Added focused tests."
    assert json.loads(capture.read_text()) == {
        "argv": [
            "run",
            "--workspace",
            str(tmp_path.resolve()),
            "--mode",
            "hands-free",
            "--format",
            "json",
            "--",
            command_text,
        ],
        "cwd": str(tmp_path.resolve()),
    }
    assert spoken == ["Added focused tests."]


def test_dashboard_activity_tracks_actual_demo_changes_and_final_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = tmp_path / "demo"
    demo.mkdir()
    (demo / "old.py").write_text("before")
    fake_bob(
        tmp_path,
        monkeypatch,
        "from pathlib import Path\n"
        "Path('demo/old.py').write_text('after')\n"
        "Path('demo/new.py').write_text('new')\n" + bob_result("Wrote demo tests."),
    )
    activity = TaskActivity()
    runner = BobCommandRunner(tmp_path, speak=lambda text: None, activity=activity)
    approval = BobApproval(runner, speak=lambda text: None, activity=activity)
    approval.request("Create tests")
    assert activity.snapshot()["stage"] == "approval"
    assert not (demo / "new.py").exists()
    assert approval.confirm()
    state = activity.snapshot()
    assert state["stage"] == "result"
    assert state["result"] == "Wrote demo tests."
    assert state["changed_files"] == ["demo/new.py", "demo/old.py"]


def test_narration_keeps_input_blocked_until_playback_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_bob(tmp_path, monkeypatch, bob_result("Hello."))
    activity = TaskActivity()
    stages = []

    def speak(text: str) -> None:
        stages.append(activity.snapshot()["stage"])
        assert activity.busy()

    BobCommandRunner(tmp_path, speak=speak, activity=activity).run("Say hello", approved=True)
    assert stages == ["speaking"]
    assert not activity.busy()


def test_runner_does_not_pass_unsupported_or_autonomous_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "argv.json"
    monkeypatch.setenv("BOB_CAPTURE", str(capture))
    fake_bob(
        tmp_path,
        monkeypatch,
        "import json, os, sys\n"
        "with open(os.environ['BOB_CAPTURE'], 'w') as f:\n"
        "    json.dump(sys.argv[1:], f)\n" + bob_result("Done."),
    )

    BobCommandRunner(tmp_path, speak=lambda text: None).run("Bob, edit tests", approved=True)

    arguments = json.loads(capture.read_text())
    assert arguments[0] == "run"
    assert "--mode" in arguments
    assert "hands-free" in arguments
    assert not {"--yolo", "--chat-mode=hands-free", "--hide-intermediary-output"} & set(arguments)


def test_flag_like_prompt_is_rejected_without_launching_bob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "argv.json"
    monkeypatch.setenv("BOB_CAPTURE", str(capture))
    fake_bob(tmp_path, monkeypatch, "import os\nopen(os.environ['BOB_CAPTURE'], 'w').write('ran')")
    runner = BobCommandRunner(tmp_path, speak=lambda text: None)

    with pytest.raises(BobCommandError, match="option-like flag"):
        runner.run("--yolo add tests", approved=True)

    assert not capture.exists()


def test_runner_requires_approval_before_launching_bob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "argv.json"
    monkeypatch.setenv("BOB_CAPTURE", str(capture))
    fake_bob(tmp_path, monkeypatch, "import os\nopen(os.environ['BOB_CAPTURE'], 'w').write('ran')")
    runner = BobCommandRunner(tmp_path, speak=lambda text: None)

    with pytest.raises(BobCommandError, match="deliberate-blink approval"):
        runner.run("Bob, add tests")

    assert not capture.exists()


def test_runner_times_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_bob(tmp_path, monkeypatch, "import time\ntime.sleep(5)")
    runner = BobCommandRunner(tmp_path, timeout=0.05, speak=lambda text: None)
    with pytest.raises(BobCommandError, match="timed out"):
        runner.run("Bob, run a slow task", approved=True)


def test_runner_rejects_missing_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_bob(tmp_path, monkeypatch, "pass")
    runner = BobCommandRunner(tmp_path, speak=lambda text: None)
    with pytest.raises(BobCommandError, match="no successful task result"):
        runner.run("Bob, report the result", approved=True)


@pytest.mark.parametrize(
    "output, message",
    [
        ("Not JSON", "invalid JSON"),
        ("[]", "invalid result object"),
        ('{"type":"result","status":"error"}', "no successful task result"),
        ('{"type":"result","status":"success","last_message":null}', "no result summary"),
        (
            '{"type":"error","message":"Tool permission denied"}\n'
            '{"type":"result","status":"success","last_message":"Done"}',
            "Tool permission denied",
        ),
    ],
)
def test_result_parser_rejects_missing_or_failed_results(output: str, message: str) -> None:
    with pytest.raises(BobCommandError, match=message):
        _result_summary(output)


def test_final_answer_and_tool_count_are_visible(capsys: pytest.CaptureFixture[str]) -> None:
    result = {
        "type": "result",
        "status": "success",
        "last_message": "I could not edit the requested file.",
        "stats": {"tool_calls": 0},
    }
    assert _result_summary(json.dumps(result)) == result["last_message"]
    output = capsys.readouterr().out
    assert "0 tool calls (not proof of file edits)" in output
    assert "I could not edit the requested file." in output


def test_bob_runs_only_after_pending_command_is_confirmed() -> None:
    calls: list[str] = []
    spoken: list[str] = []

    class Runner:
        def run(self, text: str, *, approved: bool) -> str:
            assert approved
            calls.append(text)
            return "Finished."

    now = [10.0]
    approval = BobApproval(
        Runner(),
        speak=spoken.append,
        clock=lambda: now[0],  # type: ignore[arg-type]
    )
    assert not approval.confirm()
    approval.request("Bob, add unit tests")
    assert not calls
    assert approval.confirm()
    assert calls == ["Bob, add unit tests"]
    assert spoken == ["Bob heard your command. Deliberately blink within 60 seconds to approve."]


def test_expired_confirmation_is_cancelled_without_running() -> None:
    calls: list[str] = []
    spoken: list[str] = []

    class Runner:
        def run(self, text: str, *, approved: bool) -> str:
            assert approved
            calls.append(text)
            return "Finished."

    now = [0.0]
    approval = BobApproval(
        Runner(),
        speak=spoken.append,
        clock=lambda: now[0],  # type: ignore[arg-type]
    )
    approval.request("Bob, add tests")
    now[0] = 61.0
    assert approval.confirm()
    assert not calls
    assert spoken[-1] == "Approval expired. The Bob command was cancelled."


def test_new_command_replaces_old_pending_approval() -> None:
    calls: list[str] = []
    spoken: list[str] = []

    class Runner:
        def run(self, text: str, *, approved: bool) -> str:
            assert approved
            calls.append(text)
            return "Finished."

    approval = BobApproval(Runner(), speak=spoken.append)  # type: ignore[arg-type]
    approval.request("Bob, first request")
    approval.request("Bob, second request")

    assert approval.confirm()
    assert calls == ["Bob, second request"]
    assert spoken == [
        "Bob heard your command. Deliberately blink within 60 seconds to approve.",
        "The previous Bob request was cancelled.",
        "Bob heard your command. Deliberately blink within 60 seconds to approve.",
    ]


def test_pause_during_approval_prompt_prevents_pending_command() -> None:
    spoken: list[str] = []
    approval_ref: list[BobApproval] = []

    def speak(text: str) -> None:
        spoken.append(text)
        if text.startswith("Bob heard"):
            approval_ref[0].cancel_pending()

    class Runner:
        def run(self, text: str, *, approved: bool) -> str:
            raise AssertionError("cancelled request must not launch")

    approval = BobApproval(Runner(), speak=speak)  # type: ignore[arg-type]
    approval_ref.append(approval)
    approval.request("Bob, add tests")
    assert not approval.confirm()
    assert len(spoken) == 1


@pytest.mark.parametrize("debug", [False, True])
def test_daemon_transcript_debug_is_opt_in_and_dictation_is_not_a_bob_task(
    debug: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    audio, transcriber, typer, runner = Mock(), Mock(), Mock(), Mock()
    audio.stop.return_value = np.ones(16_000, dtype=np.float32) * 0.1
    transcriber.transcribe.return_value = "private dictation sentence"
    voice = BobVoiceController(
        audio=audio,
        transcriber=transcriber,
        typer=typer,
        runner=runner,
        speak=Mock(),
        debug_transcripts=debug,
    )
    voice.start()
    voice.stop()
    output = capsys.readouterr().out
    assert ("private dictation sentence" in output) is debug
    assert "Dictation is not a Bob task" in output
    runner.run.assert_not_called()
    assert not voice.confirm_bob_command()


def test_daemon_command_reaches_bob_without_confirmation() -> None:
    audio, transcriber, typer, runner, speak = Mock(), Mock(), Mock(), Mock(), Mock()
    audio.stop.return_value = np.ones(16_000, dtype=np.float32) * 0.1
    transcriber.transcribe.return_value = "Command reply hello"
    voice = BobVoiceController(
        audio=audio, transcriber=transcriber, typer=typer, runner=runner, speak=speak
    )
    voice.start()
    voice.stop()
    typer.type_text.assert_not_called()
    runner.run.assert_called_once_with("Command reply hello", approved=True)
    assert not voice.has_pending_command()
    assert not voice.confirm_bob_command()
    speak.assert_not_called()
