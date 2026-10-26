# Push-to-talk voice

## Install and run

From the repository root on macOS arm64 / Python 3.12:

```sh
uv sync --extra voice
uv run --extra voice python scripts/voice_demo.py --download-model
uv run --extra voice python scripts/voice_demo.py --dry-run --text "Bob, add tests"
uv run --extra voice python scripts/voice_demo.py
```

The download command explicitly fetches `tiny.en` into the Hugging Face model
cache. Normal transcription uses `local_files_only=True`: it never downloads a
model or sends audio to a service. Missing models raise an error, rather than
silently switching to a cloud service. An existing local model directory can be
passed with `--model`. The initial setup requires a network connection; runtime
recognition is offline. English is currently fixed.

Tap space once to start, speak, then tap space again to close the stream and
transcribe. Do not hold space: terminals do not report key-release events and
key-repeat would toggle repeatedly. Ctrl+C finalizes an active utterance and
exits; with `--type`, finalization can type that utterance. Capture never starts
until requested. No always-on microphone, LLM router, or Bob subprocess is used.

`--dry-run` routes keyboard-entered transcripts without opening the microphone,
loading a model, downloading anything, or injecting input. It overrides `--type`.
Without `--text`, it prompts for transcripts until Ctrl+D/Ctrl+C. Live mode without
`--type` uses the microphone but only prints results.

### Dependencies and why

The optional `voice` extra adds:

- `faster-whisper`: local CPU/int8 STT, including CTranslate2, PyAV, tokenizer and
  ONNX Runtime dependencies. Normal recognition accepts NumPy samples, not files.
- `sounddevice`: PortAudio capture of float32, 16 kHz, mono audio. Already present
  transitively in this environment; explicitly declared because voice uses it.
- `pyobjc-framework-Quartz`: Unicode keyboard events and an Accessibility trust
  check, avoiding keyboard-layout-dependent `pyautogui.write`.
- `pyobjc-framework-Cocoa`: AppKit/Foundation pasteboard access for the opt-in
  paste alternative, preserving multiple clipboard items and data formats.

NumPy was already a project dependency. MLX/Vosk were installed only in an isolated
research environment and are not application dependencies. No additional test
tool was added. `uv.lock` records the selected extra and its transitive packages.

## Daemon integration

```python
from eyecontrol.voice import TextTyper, VoiceController, create_voice_controller


def on_result(text: str, kind: str) -> None:
    if kind == "command":
        print("Forward to the command handler:", text)


voice: VoiceController = create_voice_controller(on_result)
voice.start()
# After the next long blink:
voice.stop()

typer = TextTyper()
# For the daemon's type_text MCP method:
typer.type_text("Unicode dictation: café!")
```

`VoiceController` is the requested structural protocol, not a class to instantiate.
Use `create_voice_controller(on_result, type_dictation=True)` for the real adapters,
or construct `PushToTalkVoiceController` with `audio`, `transcriber`, optional
`typer`, and `router` for dependency injection. Register the listener at construction.
Model loading happens during factory construction, before the first gesture.

`start()` opens capture; `stop()` closes capture, transcribes, types dictation if a
typer is configured, then calls `on_result(text, kind)`. The base voice controller
reports commands without executing them. The daemon's `eyecontrol.voice.bob`
integration handles Bob command approval and dispatch. The original transcript,
including the wake prefix, is preserved for the listener. Do not also type
dictation in the listener when the controller has a typer: that would duplicate it.

Repeated start/stop calls are idempotent. Empty recordings/transcripts produce no
result. Capture, STT, permission, typing, and listener errors propagate to the
caller. `stop()` is synchronous and serialized: call it on a worker, not a camera
or GUI event loop. Do not invoke `start()` recursively from a finalizing callback.
The package does not supply the daemon's status/error UI or thread scheduling.

Default wake words are `bob` and `command`; case and whitespace are normalized for
classification, with a required word/punctuation boundary (not `bobcat`). Direct
commands are exact normalized `scroll down`, `scroll up`, `pause`, `stop listening`,
optionally ending in `.`, `!`, or `?`. Everything else is dictation. Configure an
`IntentRouter` or repeat `--wake-word` to replace the defaults. Wake-prefixed
ordinary prose will also be classified as command; there is no semantic classifier.

## Privacy and capture limits

**Normal capture keeps audio only in process memory and never writes audio to disk.**
The stream is closed on stop, captured chunks are released (including on errors),
and there is no audio logging. This is not a guarantee against OS swap/crash dumps
or an application supplied by a caller retaining the NumPy array.

The default limit is 60 seconds (about 3.84 MB of float32 samples). Once exceeded,
additional blocks are discarded; stopping reports an error instead of typing a
truncated utterance. The stream remains open until `stop()`; the application must
still issue stop. PortAudio overflow likewise rejects the utterance. No result is
silently fabricated after capture errors.

The demo prints transcripts to the terminal. The optional paste backend briefly
exposes dictated text to the system pasteboard and potentially clipboard managers.
Quartz is the default and does not mutate the clipboard.

The separate benchmark **requires explicit `--synthetic` consent** and writes
temporary, generated speech files, never microphone recordings. Those files are
deleted before model inference:

```sh
uv run --extra voice python scripts/voice_benchmark.py --synthetic
```

## Engine investigation and measured results

Test host: Apple M4 Max, arm64, Python 3.12.15, uv 0.13.5. All three candidate
packages installed and imported. MLX reported Metal available. This establishes
local package compatibility, not live microphone usability.

Synthetic speech was generated by macOS `say`, not a person's microphone. Phrase:
**"Hello Bob, please add unit tests for this file."** Duration approximately
2.70 seconds. Timings are complete batch transcription after all samples are
available, measured with `perf_counter`; they exclude the human stop gesture,
device shutdown, typing, and the time the user waits before stopping. They are
proxies for end-of-speech latency, not measured live end-to-end latency.

| Engine / model | On-disk model | Initialization | Three batch calls (seconds) |
| --- | --- | --- | --- |
| faster-whisper 1.2.1 / tiny.en, CPU int8, 4 threads, beam 1, VAD | 78,090,594 bytes total snapshot (~78.1 MB), 39M parameters | 0.131 s with imports cached; 6.964–9.280 s for fresh-process constructor including imports | Initial probe: 0.136, 0.115, 0.116; production adapter: 0.582–0.691 first call, 0.114–0.116 warm |
| mlx-whisper 0.4.3 / mlx-community/whisper-tiny, multilingual, Metal | 74,420,189 bytes snapshot; weights 74,418,182 bytes, 39M parameters | Included in first call | 0.125, 0.021, 0.021 with model cached and compiled kernels available |
| Vosk 0.3.44 / vosk-model-small-en-us-0.15 | ZIP 41,205,931 bytes; extracted 70,898,967 bytes | 0.123 s with imports cached | 0.402, 0.404, 0.412 |

All three recovered the words on this phrase. Whisper engines provided punctuation;
Vosk returned lowercase words without punctuation. Vosk calls include the whole
utterance through a fresh recognizer and `FinalResult`, not a streaming recognizer
prefed before the timing interval. The first faster-whisper probe used PyAV decode;
the production benchmark and final MLX probe used macOS `afconvert` (2.699875 s
versus 2.6976875 s after PyAV resampling). These are the same generated phrase,
not a byte-identical resampled fixture.

Cold-start numbers vary substantially with imports, VAD initialization and Metal
kernel caches. An earlier MLX run on a **different**, 1.609-second phrase ("Bob,
add unit tests.") took 7.492 s on the first call, then 0.025/0.016 s, and
misrecognized "add" as "Ed". Do not compare that run directly to the table.

**Selection: faster-whisper tiny.en.** MLX won warm latency on this M4 Max, but
faster-whisper's ~0.12 s warm batch time is reasonable for a first English
push-to-talk implementation, uses a straightforward CPU path, and avoids the
MLX research environment's ~1.1 GB footprint including Torch/MLX/Numba/SciPy.
Warm speed alone is not a usability or accuracy verdict. The `Transcriber`
protocol makes future MLX/Vosk substitution possible; no unused runtime fallback
or automatic cloud backend was added.

### Install / runtime findings

- `faster-whisper==1.2.1`, `mlx-whisper==0.4.3`, and `vosk==0.3.44` installed
  successfully for Python 3.12 arm64. The resolver selected Vosk 0.3.44 rather
  than the latest PyPI 0.3.45. No source compilation failure was observed.
- MLX installed `mlx==0.32.4`, `mlx-metal==0.32.4`, and `torch==2.14.1`. Reported
  wheel downloads included Metal 74.5 MiB and Torch 121.4 MiB.
- The guessed model repository `mlx-community/whisper-tiny.en` returned HTTP 401 /
  repository-not-found twice; the documented `mlx-community/whisper-tiny`
  downloaded and ran successfully. No authentication token was needed for it.
- Faster-whisper's `decode_audio` rejected PyAV 19's removed `metadata_errors`
  keyword during the first file-based probe. That exploratory probe used a shim
  removing that keyword. **Production has no shim and never calls `decode_audio`:**
  it passes float32 arrays directly. The reproducible benchmark uses `afconvert`.
  Do not assume file-based faster-whisper helpers work with this resolved PyAV.
- An initial non-isolated Pyright run encountered missing dependencies while
  other work changed the shared `.venv`. Final voice checks use
  `uv run --isolated --extra voice` to avoid this race.
- PyObjC framework exports are dynamic; small typed protocols/casts describe the
  native boundary, without disabling Pyright or using `Any` for application logic.
- A native probe found `Quartz.AXIsProcessTrusted` is not exported by this Quartz
  build. Production uses the available CoreGraphics `CGPreflightPostEventAccess`
  instead, a non-prompting check for event-post permission. Native Unicode event
  creation/set/get roundtripped `café — £5! 👋` (13 UTF-16 units) without posting
  input. This does not validate delivery to TextEdit.

Sources consulted: [faster-whisper package/docs](https://pypi.org/project/faster-whisper/),
[MLX Whisper package/docs](https://pypi.org/project/mlx-whisper/),
[Vosk package](https://pypi.org/project/vosk/),
[Vosk official models](https://alphacephei.com/vosk/models),
[MLX tiny model metadata](https://huggingface.co/mlx-community/whisper-tiny).
Models and dependencies are used as libraries/artifacts; no third-party source
implementation was copied.

## Manual verification: still required

**Live microphone capture, Accessibility input injection, and a focused TextEdit
test have not been verified.** Fake adapters do not establish real input delivery.

1. Install/cache the model using the commands above. In **System Settings >
   Privacy & Security > Microphone**, approve the actual terminal or VS Code host.
   Run the live demo without `--type`, tap space, speak, tap space. Confirm silence
   while idle and the microphone indicator disappearing after stop. If macOS
   requires it, quit and reopen the launching app after granting permission.
   Microphone permission must be changed in macOS System Settings.
2. Confirm a dictation phrase and each command prefix/direct command. Measure
   wall-clock stop-to-output on your own speech, including a noisy-room sample,
   names, code identifiers, punctuation, accented words and dysarthric speech
   where applicable. Tiny English does not establish general dictation accuracy.
   Silence/VAD guards reduce but do not eliminate Whisper hallucination.
3. Approve the same host in **Privacy & Security > Accessibility**; restart if
   required. Open a disposable TextEdit document in plain-text mode. Run:
   `uv run --extra voice python scripts/voice_demo.py --type --focus-delay 5`.
   Dictate, tap space to stop, then focus TextEdit during the countdown. Verify
   punctuation and Unicode, and confirm a Bob command is printed but not typed.
   The terminal must be focused again to receive the next space hotkey.
4. To check exact Unicode rather than STT's spelling, focus disposable TextEdit
   during this delay and inspect the result:

   ```sh
   uv run --extra voice python -c 'import time; from eyecontrol.voice import TextTyper; time.sleep(5); TextTyper().type_text("café — £5! 👋\nSecond line.")'
   ```

   Quartz Unicode event behavior depends on the target app, especially newline,
   secure fields and terminal shortcut handling. No reliable claim about those
   targets is made without this test.
5. Compare `--type --backend clipboard --focus-delay 5`. Copy formatted text or an
   image first. After dictation, verify the text arrived in TextEdit and the old
   clipboard still pastes correctly. This backend snapshots every item/data type
   and restores in `finally`, including error paths. It avoids overwriting a new
   user copy detected by the pasteboard change count. However, the 0.3-second
   wait is **not** an app acknowledgment; a slow target may paste the restored
   clipboard instead. Concurrent clipboard writers and lazy/promised clipboard
   data can also race. Therefore clipboard paste is opt-in, not the default.

Quartz is the provisional reliability choice because it avoids those clipboard
races and preserves Unicode at the event boundary. Neither backend is declared
live-verified or universally reliable.

## Automated validation

These commands require no microphone permission, cached model, or GUI:

```sh
uv run --isolated --extra voice ruff check src/eyecontrol/voice tests/test_voice.py scripts/voice_demo.py scripts/voice_benchmark.py
uv run --isolated --extra voice ruff format --check src/eyecontrol/voice tests/test_voice.py scripts/voice_demo.py scripts/voice_benchmark.py
uv run --isolated --extra voice pyright src/eyecontrol/voice scripts/voice_demo.py scripts/voice_benchmark.py
uv run --isolated --extra voice pytest -q tests/test_voice.py
```

The tests cover prefix boundaries, configuration, direct commands, injected audio
and recognition, repeated lifecycle calls, error propagation/recovery, bounded
capture, reused capture buffers, release after shutdown errors, Unicode chunking
and surrogate handling, clipboard restoration and concurrent-copy behavior.
The synthetic benchmark is separate and does require the preinstalled model.

Final integration snapshot (2026-10-26): repository-wide Ruff lint passed,
Ruff format reported 48 files already formatted, Pyright reported zero
errors/warnings, and pytest reported **95 passed in 2.72 s**. The voice-only suite
has **44 tests**. These are historical validation results, not claims about
subsequent changes. The non-prompting event permission check
returned true for the test host, but no keyboard event was posted and no live
microphone/TextEdit session was run.
