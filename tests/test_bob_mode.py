import json
import re
from pathlib import Path

import pytest


def edit_pattern() -> re.Pattern[str]:
    config = Path(__file__).resolve().parents[1] / ".bob" / "custom_modes.yaml"
    line = next(line for line in config.read_text().splitlines() if "- fileRegex:" in line)
    return re.compile(json.loads(line.split("fileRegex:", 1)[1].strip()))


@pytest.mark.parametrize(
    "path",
    [
        "demo/test_sorter.py",
        "demo/tests/test_sorter.py",
        "/Users/sunayhegde/Bob-Hackathon/demo/test_sorter.py",
        "/Users/sunayhegde/Bob-Hackathon/demo/tests/test_sorter.py",
    ],
)
def test_demo_mode_accepts_relative_and_trusted_absolute_paths(path: str) -> None:
    assert edit_pattern().search(path)


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/demo/test_sorter.py",
        "/Users/sunayhegde/other/demo/test_sorter.py",
        "/Users/sunayhegde/Bob-Hackathon/src/test_sorter.py",
        "src/test_sorter.py",
        "demo/",
        "demo/../src/file.py",
        "/Users/sunayhegde/Bob-Hackathon/demo/../src/file.py",
        "demo/tests/../../src/file.py",
        "demo/.env",
        "demo/tests/.env",
        "demo/.git/config",
        "demo/models/model.task",
        "demo/tests/secrets/key",
        "demo//test.py",
    ],
)
def test_demo_mode_rejects_outside_and_protected_paths(path: str) -> None:
    assert not edit_pattern().search(path)
