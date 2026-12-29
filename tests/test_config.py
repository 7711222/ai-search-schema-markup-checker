"""The `prompts.yaml` loader, its fingerprint and the dry run. Nothing here needs a key or the network."""

import copy
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ai_search_schema_markup_checker import cli, config, settings

ROOT = Path(__file__).parent.parent
CASE = ROOT / "cases" / "01-multi-location-service-area" / "prompts.yaml"


@pytest.fixture
def data():
    return yaml.safe_load(CASE.read_text(encoding="utf-8"))


def problems(data) -> str:
    with pytest.raises(config.ConfigError) as caught:
        config.parse(data)
    return "\n".join(caught.value.problems)


@pytest.mark.parametrize("path", sorted(ROOT.glob("cases/*/prompts.yaml")), ids=lambda p: p.parent.name)
def test_every_plan_in_the_library_loads(path):
    assert config.load(path).planned_calls >= 1


def test_case_01_loads():
    plan = config.load(CASE)
    assert plan.providers == ["openai", "anthropic", "perplexity"]
    assert (len(plan.prompts), plan.runs_per_prompt, plan.max_calls, plan.planned_calls) == (7, 5, 110, 105)
    assert plan.prompts[0].id == "branch-cities" and plan.prompts[0].expected_facts == ["Cathedral City", "Rancho Mirage"]


@pytest.mark.parametrize("field, value, message", [
    ("id", None, "id must use"),
    ("id", "../escape", "id must use"),
    ("id", "Branch Cities", "id must use"),
    ("kind", "other", "kind must be named or unnamed"),
    ("role", "tset", "role must be test or control"),
    ("text", "  ", "text is empty"),
    ("expected_facts", [], "expected_facts needs at least one"),
    ("expected_facts", [1987], "Put quotes around numbers"),
    ("expected_sources", "example.com", "expected_sources needs at least one"),
])
def test_a_bad_prompt_is_named(data, field, value, message):
    data["prompts"][1][field] = value
    found = problems(data)
    assert "prompt 2" in found and message in found


@pytest.mark.parametrize("field", ["id", "kind", "role", "text", "expected_facts", "expected_sources"])
def test_every_prompt_field_is_required(data, field):
    del data["prompts"][0][field]
    assert field in problems(data)


@pytest.mark.parametrize("field, value, message", [
    ("prompts", [], "add at least one prompt"),
    ("prompts", ["just text"], "prompt 1: must hold"),
    ("providers", [], "providers: list at least one"),
    ("providers", ["gemini"], "gemini isn't available"),
    ("providers", ["openai", "openai"], "openai is listed twice"),
    ("runs_per_prompt", 0, "runs_per_prompt: must be a whole number"),
    ("runs_per_prompt", True, "runs_per_prompt: must be a whole number"),
    ("max_calls", "110", "max_calls: must be a whole number"),
    ("max_calls", None, "max_calls: must be a whole number"),
    ("change", ["x"], "change: must hold"),
])
def test_a_bad_setting_is_named(data, field, value, message):
    data[field] = value
    assert message in problems(data)


def test_a_repeated_id_and_a_plan_with_only_controls_are_refused(data):
    twice = copy.deepcopy(data)
    twice["prompts"][1]["id"] = twice["prompts"][0]["id"]
    assert "used twice" in problems(twice)
    for prompt in data["prompts"]:
        prompt["role"] = "control"
    assert "role: test" in problems(data)


def test_a_plan_with_no_control_question_is_refused(data):
    """Without one the paid runs can only end in "inconclusive"."""
    for prompt in data["prompts"]:
        prompt["role"] = "test"
    assert "role: control" in problems(data)


def test_every_problem_is_listed_at_once(data):
    data["max_calls"] = 0
    data["prompts"][0]["role"] = "x"
    data["prompts"][3]["text"] = ""
    assert len(problems(data).splitlines()) == 3


def test_a_file_that_is_not_yaml_is_explained(tmp_path):
    path = tmp_path / "prompts.yaml"
    path.write_text("prompts: [\n", encoding="utf-8")
    with pytest.raises(config.ConfigError, match="valid YAML near line"):
        config.load(path)


def test_the_hash_ignores_only_the_two_fields_filled_in_later(data):
    original = config.config_hash(data)
    later = copy.deepcopy(data)
    later["change"]["changed_at"] = "2026-12-30T09:00:00-08:00"
    later["change"]["seen_evidence"] = "crawler log line 12"
    assert config.config_hash(later) == original
    del later["change"]["changed_at"], later["change"]["seen_evidence"]
    assert config.config_hash(later) == original
    assert config.config_hash(dict(reversed(data.items()))) == original

    def changed(edit):
        other = copy.deepcopy(data)
        edit(other)
        return config.config_hash(other) != original

    assert changed(lambda d: d["prompts"][0].update(text="Something else?"))
    assert changed(lambda d: d["prompts"][0]["expected_facts"].append("Indio"))
    assert changed(lambda d: d["prompts"].reverse())
    assert changed(lambda d: d["providers"].pop())
    assert changed(lambda d: d.update(runs_per_prompt=6))
    assert changed(lambda d: d["change"].update(description="Another change"))


def test_the_hash_does_not_change_the_loaded_data(data):
    data["change"]["changed_at"] = "2026-12-30"
    config.config_hash(data)
    assert data["change"]["changed_at"] == "2026-12-30"


def test_dry_run_prints_the_plan_and_touches_nothing_else(tmp_path, monkeypatch, capsys):
    def forbidden(*_, **__):
        raise AssertionError("a dry run must not reach this")

    from ai_search_schema_markup_checker import engines, runner, scoring

    for name in settings.ENV_KEYS.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    for target, name in [(socket, "socket"), (settings, "load"), (settings, "read_env_file"), (cli, "load_vocab"),
                         (cli, "HttpFetcher"), (cli, "run_test_command"), (engines, "ask"), (runner, "ask"),
                         (runner, "run"), (runner, "ask_each"), (runner, "score_answer"), (runner, "estimate_text"),
                         (scoring, "score_answer")]:
        monkeypatch.setattr(target, name, forbidden)
    assert cli.main(["test", "--config", str(CASE), "--dry-run"]) == 0
    out = capsys.readouterr().out
    for expected in ("Prompts: 7 (5 test, 2 control)", "openai: gpt-5.5-2026-04-23", "anthropic: claude-opus-5-6",
                     "perplexity: perplexity/sonar", "runs_per_prompt: 5", "Planned calls: 105", "max_calls: 110"):
        assert expected in out
    assert out.rstrip().endswith("Dry run: no API calls made.")
    assert list(tmp_path.iterdir()) == []


def test_dry_run_never_loads_the_code_that_asks_scores_or_saves(tmp_path):
    script = ("import json, sys\nfrom ai_search_schema_markup_checker.cli import main\n"
              f"code = main(['test', '--config', {str(CASE)!r}, '--dry-run'])\n"
              "print(json.dumps([code, sorted(sys.modules)]))")
    done = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True, check=True)
    code, modules = json.loads(done.stdout.splitlines()[-1])
    assert code == 0
    unwanted = {"anthropic"} | {f"ai_search_schema_markup_checker.{m}" for m in
                               ("engines", "providers", "runner", "scoring", "trace", "results_report", "store", "score", "cost", "compare")}
    assert not unwanted & set(modules)


def test_dry_run_warns_when_the_plan_is_over_max_calls(data):
    data["max_calls"] = 104
    plan = config.parse(data)
    assert "Planned calls (105) exceed max_calls in the test plan (104)" in config.dry_run_text(plan, "x.yaml")
    assert "Planned calls (105) exceed --max-calls (10)" in config.dry_run_text(plan, "x.yaml", 10)


def test_a_live_run_needs_a_label(monkeypatch, capsys):
    monkeypatch.setattr(cli, "test_config_command", lambda *_, **__: pytest.fail("a live run started"))
    with pytest.raises(SystemExit) as stopped:
        cli.main(["test", "--config", str(CASE)])
    assert stopped.value.code == 2 and "--label" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [
    [], ["facts.yaml", "--config", str(CASE)], ["facts.yaml", "--dry-run"], ["--dry-run"],
    ["facts.yaml", "--label", "baseline-1"],
    ["--config", str(CASE), "--dry-run", "--engines", "openai"], ["--config", str(CASE), "--dry-run", "--repeats", "2"],
])
def test_unclear_commands_stop(monkeypatch, extra):
    monkeypatch.setattr(cli, "run_test_command", lambda *_, **__: pytest.fail("a live run started"))
    with pytest.raises(SystemExit) as stopped:
        cli.main(["test", *extra])
    assert stopped.value.code == 2


def test_a_missing_or_broken_plan_is_explained(tmp_path, capsys):
    assert cli.main(["test", "--config", str(tmp_path / "none.yaml"), "--dry-run"]) == 2
    assert "not found" in capsys.readouterr().err
    broken = tmp_path / "prompts.yaml"
    broken.write_text("prompts: []\n", encoding="utf-8")
    assert cli.main(["test", "--config", str(broken), "--dry-run"]) == 2
    assert "needs fixing" in capsys.readouterr().err
