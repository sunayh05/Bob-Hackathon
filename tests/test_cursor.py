import pytest

from eyecontrol.actions.cursor import PyAutoGuiCursor


def test_dry_run_moves_are_quiet_but_clicks_are_visible(capsys: pytest.CaptureFixture[str]) -> None:
    cursor = PyAutoGuiCursor(dry_run=True)
    for index in range(100):
        cursor.move_to(index, index)
    assert capsys.readouterr().out == ""
    cursor.click()
    assert capsys.readouterr().out == "DRY RUN click()\n"
