"""Check demo prerequisites without opening a camera, microphone, or GUI window."""

from eyecontrol.preflight import main

if __name__ == "__main__":
    raise SystemExit(main())
