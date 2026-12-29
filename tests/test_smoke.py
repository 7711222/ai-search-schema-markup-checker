"""The `proof` command starts, lists every command, and is honest about the ones not built yet."""

import pytest

from ai_search_schema_markup_checker import build, fetch
from ai_search_schema_markup_checker.cli import main


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit) as done:
        main(["--help"])
    assert done.value.code == 0
    shown = capsys.readouterr().out
    listed = shown[shown.index("{") + 1:shown.index("}")].split(",")
    assert set(listed) == {"check", "init", "build", "test", "report", "settings",
                           "bible", "plan", "check-draft", "compare"}


def test_the_plan_and_draft_commands_are_built(capsys):
    with pytest.raises(SystemExit):
        main(["bible", "--help"])
    shown = capsys.readouterr().out
    assert "--urls" in shown and "Not built yet" not in shown
    with pytest.raises(SystemExit):
        main(["check-draft", "--help"])
    assert "--dir" in capsys.readouterr().out


def test_unknown_options_are_still_rejected(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["check", "https://example.com", "--no-such-option"])
    assert stopped.value.code == 2
    assert "unrecognized arguments: --no-such-option" in capsys.readouterr().err


def test_credit_and_contact_go_to_john_strozier():
    assert build.REPO_URL.startswith("https://github.com/JohnStroz")
    assert f'<a href="{build.REPO_URL}" rel="nofollow">John Strozier</a>' in build.credit()
    assert fetch.USER_AGENT.endswith("(+https://johnstrozier.com)")
