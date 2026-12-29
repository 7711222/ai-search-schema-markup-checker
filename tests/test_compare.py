"""`proof compare`: the pass rule at its boundaries, the refusals and the report. Every run here is made up."""

import json
import re
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

import compare_runs
from ai_search_schema_markup_checker import cli, compare, config, report
from ai_search_schema_markup_checker.compare import CHANGE, INCONCLUSIVE, MODEL_CHANGED, NO_CHANGE, NO_DATA, NOT_SEEN

ROOT = Path(__file__).parent.parent
FIXTURE = compare_runs.FIXTURE
SENTENCE = "These results show what the APIs answer. A person using the apps may see something different."


def row(role="test", cited=False, ran=True, ok=True, asked="m-1", answered="m-1", kind="named"):
    scores = {"status": "ok" if ok else NO_DATA, "search_ran": ran if ok else None, "expected_citation": cited if ok else None,
              "expected_fact": cited if ok else None, "facts": [], "mention": cited if ok and kind == "unnamed" else None}
    return {"provider": "openai", "prompt_role": role, "prompt_kind": kind, "model_requested": asked,
            "model_returned": answered if ok else "", "scores": scores, "error": "" if ok else "HTTP 500: made up"}


def phase(test=(5, 25), control=(8, 10), extra=(), **models):
    """Counts as (yes, out of)."""
    return [*(row("test", i < test[0], **models) for i in range(test[1])),
            *(row("control", i < control[0], **models) for i in range(control[1])), *extra]


def judge(*phases, seen=True):
    return compare.judge("openai", list(phases), seen)


# --- the pass rule ---

@pytest.mark.parametrize("first, second, after, shown, outcome", [
    ((5, 25), (5, 25), (10, 25), "+20 points", CHANGE),             # exactly 20
    ((10, 25), (10, 25), (5, 25), "-20 points", CHANGE),            # a drop counts too
    ((5, 25), (6, 25), (10, 24), "+19.7 points", INCONCLUSIVE),     # 20 only if rounded
    ((5, 25), (6, 25), (8, 25), "+10 points", NO_CHANGE),           # exactly 10
    ((6, 25), (5, 25), (3, 25), "-10 points", NO_CHANGE),
    ((5, 25), (5, 25), (7, 23), "+10.4 points", INCONCLUSIVE),      # 10 only if rounded
    ((5, 25), (5, 25), (5, 25), "0 points", NO_CHANGE),
    ((0, 25), (0, 25), (0, 25), "0 points", NO_CHANGE),             # a real zero is a result, not "no data"
    ((4, 25), (5, 25), (12, 25), "+30 points", CHANGE),
])
def test_how_far_after_moved(first, second, after, shown, outcome):
    result = judge(phase(first), phase(second), phase(after))
    assert (result.rules[0].found, result.outcome) == (shown, outcome)


@pytest.mark.parametrize("first, second, shown, steady", [
    ((4, 20), (6, 20), "10 points", False),      # exactly 10
    ((6, 20), (4, 20), "10 points", False),
    ((8, 25), (10, 24), "9.7 points", True),     # 10 only if rounded
    ((4, 25), (6, 23), "10.1 points", False),
])
@pytest.mark.parametrize("after", [(25, 25), "average"])
def test_how_far_apart_the_baselines_are(first, second, shown, steady, after):
    if after == "average":
        middle = (Fraction(*first) + Fraction(*second)) / 2
        after = (middle.numerator, middle.denominator)
    result = judge(phase(first), phase(second), phase(after))
    assert (result.rules[1].found, result.rules[1].met) == (shown, steady)
    assert (result.outcome == INCONCLUSIVE) is not steady


@pytest.mark.parametrize("first, second, after, shown, steady", [
    ((8, 10), (8, 10), (9, 10), "+10 points", False),    # exactly 10, which is one answer out of ten
    ((8, 10), (8, 10), (7, 10), "-10 points", False),
    ((7, 9), (7, 9), (7, 8), "+9.7 points", True),       # 10 only if rounded
    ((8, 10), (9, 10), (9, 10), "+5 points", True),
])
@pytest.mark.parametrize("test_after", [(5, 25), (20, 25)])
def test_how_far_the_controls_moved(first, second, after, shown, steady, test_after):
    result = judge(phase(control=first), phase(control=second), phase(test_after, after))
    assert (result.rules[2].found, result.rules[2].met) == (shown, steady)
    assert (result.outcome == INCONCLUSIVE) is not steady


def test_a_number_just_short_of_the_line_is_never_shown_as_the_line():
    assert compare.points(Fraction(19999, 100000)) == "19.999 points"
    assert compare.points(Fraction(-10001, 100000), signed=True) == "-10.001 points"
    assert compare.points(Fraction(1, 100)) == "1 point" and compare.points(None) == "no data"


def test_the_change_must_have_been_seen():
    assert judge(phase(), phase(), phase((20, 25)), seen=False).outcome == NOT_SEEN
    assert judge(phase(), phase(), phase(), seen=False).outcome == NOT_SEEN


@pytest.mark.parametrize("which", [0, 1, 2])
@pytest.mark.parametrize("field", ["asked", "answered"])
def test_a_different_model_in_any_phase_is_caught(which, field):
    phases = [phase(), phase(), phase((20, 25))]
    phases[which] = phase((20, 25) if which == 2 else (5, 25), **{field: "m-2"})
    assert judge(*phases).outcome == MODEL_CHANGED


def test_one_answer_from_another_model_is_enough():
    after = phase((20, 25))
    after[3]["model_returned"] = "m-2"
    assert judge(phase(), phase(), after).outcome == MODEL_CHANGED
    after[3]["model_returned"] = ""  # the API stopped saying which model answered
    assert judge(phase(), phase(), after).outcome == MODEL_CHANGED


def test_a_failed_call_that_names_no_model_is_not_a_model_change():
    assert judge(phase(), phase(), phase((20, 25), extra=[row(ok=False)])).outcome == CHANGE


@pytest.mark.parametrize("which", [0, 1, 2])
def test_an_engine_with_no_valid_answers_is_no_data(which):
    phases = [phase(), phase(), phase((20, 25))]
    phases[which] = [row(ok=False)] * 35
    result = judge(*phases)
    assert result.outcome == NO_DATA and result.counts["citation"][which] is None
    assert result.failures[which] == {"HTTP 500: made up": 35} and result.rules[0].found == "no data"


@pytest.mark.parametrize("gap", [
    dict(test=(0, 0)), dict(control=(0, 0)),
    dict(test=(0, 0), control=(0, 0), extra=[row(cited=True, ran=False)] * 25 + [row("control", True, ran=False)] * 10),
])
def test_nothing_to_count_is_inconclusive_not_zero(gap):
    result = judge(phase(), phase(), phase(**gap))
    assert result.outcome == INCONCLUSIVE and "no " in result.why[0]


def test_answers_without_a_search_never_move_the_result():
    result = judge(phase(), phase(), phase(extra=[row(cited=True, ran=False)] * 20))
    assert result.outcome == NO_CHANGE and result.counts["citation"][2] == {"yes": 5, "of": 25}
    assert result.no_search == [0, 0, 20] and result.memory_counts["citation"][2] == {"yes": 20, "of": 20}


def test_which_result_wins_when_several_apply():
    noisy, other = phase((15, 25)), phase((20, 25), answered="m-2")
    failed = [row(ok=False)] * 35
    assert judge(phase(), noisy, failed, seen=False).outcome == NO_DATA
    assert judge(phase(), noisy, other, seen=False).outcome == NOT_SEEN
    assert judge(phase(), noisy, other).outcome == MODEL_CHANGED
    assert judge(phase(), noisy, phase((25, 25))).outcome == INCONCLUSIVE
    several = judge(phase(), noisy, other, seen=False)
    assert [r.met for r in several.rules] == [True, False, True, False, False]


# --- whole runs, from files ---

@pytest.fixture
def runs(tmp_path):
    """A copy of the saved example, without its report."""
    folder = tmp_path / "round-1"
    shutil.copytree(FIXTURE, folder, ignore=shutil.ignore_patterns("report*.md"))
    return folder


def edit(folder, label, change):
    path = folder / label / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def fill_in(folder, **fields):
    """Set changed_at or seen_evidence in prompts.yaml and in the saved After run."""
    path = folder / "prompts.yaml"
    text = path.read_text(encoding="utf-8")
    for key, value in fields.items():
        text = re.sub(rf'(?m)^  {key}: .*$', f'  {key}: "{value}"', text)
    path.write_text(text, encoding="utf-8")
    edit(folder, "after", lambda d: d["change"].update(fields))


def results(folder):
    return {e.name: e.outcome for e in compare.load(folder).engines}


def test_the_saved_example_is_what_the_storage_code_writes(tmp_path):
    shutil.copy(FIXTURE / "prompts.yaml", tmp_path)
    compare_runs.make_runs(tmp_path, compare_runs.FIXTURE_RUNS)
    for label in compare.PHASES:
        made, saved = (json.loads((f / label / "results.json").read_text(encoding="utf-8")) for f in (tmp_path, FIXTURE))
        made.pop("tool_version"), saved.pop("tool_version")
        assert made == saved


def test_the_example_command(runs, monkeypatch, capsys):
    monkeypatch.setattr("socket.socket", lambda *_, **__: pytest.fail("compare used the network"))
    assert cli.main(["compare", "--dir", str(runs)]) == 0
    assert capsys.readouterr().out.splitlines() == ["openai: change", "anthropic: no change found", "perplexity: inconclusive"]
    text = (runs / "report.md").read_text(encoding="utf-8")
    assert "4 of 25 (16%) | 5 of 25 (20%) | 12 of 25 (48%) | +30 points" in text
    assert "15 of 22 (68.2%)" in text and "After, 1 call: RuntimeError: HTTP 503: made-up failure" in text
    assert text.count(SENTENCE) == 2 and "One site is one case study." in text
    assert "`no data`, `change not seen`, `model changed`, `inconclusive`, then `change` or `no change found`" in text
    assert "pages the answer cites" in text and "every page the search returned" in text


def test_no_table_row_holds_two_engines_and_nothing_is_ranked(runs):
    text = report.comparison_to_markdown(compare.load(runs))
    names = list(report.ENGINE_NAMES.values())
    summary = text[text.index("## Results"):text.index(f"## {names[0]}")]
    assert [n for line in summary.splitlines() for n in names if line.startswith(f"| {n}")] == names  # test plan order
    assert "%" not in summary and " of 2" not in summary
    for line in text.splitlines():
        assert sum(n in line for n in names) <= 1
    assert not re.search(r"\b(best|worst|winner|better|beats|leads)\b", text, re.I)


def test_an_existing_report_is_never_overwritten(runs, capsys):
    (runs / "report.md").write_text("mine", encoding="utf-8")
    assert cli.main(["compare", "--dir", str(runs)]) == 2
    assert "already exists; not overwriting it" in capsys.readouterr().err
    assert (runs / "report.md").read_text(encoding="utf-8") == "mine"
    assert cli.main(["compare", "--dir", str(runs), "--output", str(runs / "report-2.md")]) == 0
    assert cli.main(["compare", "--dir", str(runs), "--output", str(runs / "report-2.md")]) == 2


def refused(folder, capsys) -> str:
    before = sorted(folder.rglob("*"))
    assert cli.main(["compare", "--dir", str(folder)]) == 2
    shown = capsys.readouterr()
    assert shown.out == "" and "can't be compared" in shown.err and "No report was written." in shown.err
    assert sorted(folder.rglob("*")) == before
    return shown.err


@pytest.mark.parametrize("label", compare.PHASES)
def test_refuses_a_different_test_plan(runs, capsys, label):
    edit(runs, label, lambda d: d.update(config_hash="0" * 64))
    assert "The test plan isn't the same in all three runs" in refused(runs, capsys)


@pytest.mark.parametrize("label", compare.PHASES)
def test_refuses_when_a_phase_is_missing(runs, capsys, label):
    shutil.rmtree(runs / label)
    assert f"The {label} run is missing" in refused(runs, capsys)


@pytest.mark.parametrize("label", compare.PHASES)
def test_refuses_an_incomplete_run(runs, capsys, label):
    edit(runs, label, lambda d: d.update(status="incomplete", results=d["results"][:4]))
    assert f"The {label} run is incomplete: 4 of 105 calls" in refused(runs, capsys)


def test_refuses_a_complete_run_with_answers_removed(runs, capsys):
    edit(runs, "after", lambda d: d["results"].pop())
    assert "incomplete: 104 of 105" in refused(runs, capsys)


def test_every_missing_or_incomplete_run_is_named_at_once(runs, capsys):
    shutil.rmtree(runs / "baseline-1")
    edit(runs, "after", lambda d: d.update(status="incomplete"))
    shown = refused(runs, capsys)
    assert "baseline-1 run is missing" in shown and "after run is incomplete" in shown


def test_refuses_runs_scored_by_different_rules(runs, capsys):
    edit(runs, "after", lambda d: d.update(scoring_rules=99))
    assert "scoring rules isn't the same in all three runs" in refused(runs, capsys)


def test_refuses_a_plan_edited_after_the_runs(runs, capsys):
    path = runs / "prompts.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Rancho Mirage", "Indio"), encoding="utf-8")
    assert "was edited after the runs" in refused(runs, capsys)


@pytest.mark.parametrize("text", ["", "{", "[]", '{"status": "complete"}'])
def test_a_damaged_file_is_explained(runs, capsys, text):
    (runs / "after" / "results.json").write_text(text, encoding="utf-8")
    assert "is damaged" in refused(runs, capsys)


def test_damaged_answers_and_a_missing_folder_are_explained(runs, tmp_path, capsys):
    edit(runs, "after", lambda d: d["results"][0].pop("scores"))
    assert "damaged" in refused(runs, capsys)
    assert cli.main(["compare", "--dir", str(tmp_path / "none")]) == 2
    assert "Folder not found" in capsys.readouterr().err


def test_no_evidence_means_change_not_seen_for_every_engine(runs):
    fill_in(runs, seen_evidence="")
    assert set(results(runs).values()) == {NOT_SEEN}
    assert "none recorded" in report.comparison_to_markdown(compare.load(runs))


def test_runs_compare_without_a_prompts_file(runs):
    (runs / "prompts.yaml").unlink()
    assert results(runs)["openai"] == CHANGE


def test_a_failed_engine_shows_no_data_and_the_others_still_count(runs):
    def fail(data):
        for r in data["results"]:
            if r["provider"] == "perplexity":
                r["scores"].update(status=NO_DATA, search_ran=None, expected_citation=None, expected_fact=None, mention=None)
                r.update(error="HTTP 401: <b>not | allowed</b>\n# heading", model_returned="")

    edit(runs, "after", fail)
    assert results(runs) == {"openai": CHANGE, "anthropic": NO_CHANGE, "perplexity": NO_DATA}
    text = report.comparison_to_markdown(compare.load(runs))
    section = text[text.index("## Perplexity"):text.index("## Run details")]
    assert "| 8 of 25 (32%) | 13 of 25 (52%) | no data | no data |" in section and "| 0 of" not in section
    assert "After, 35 calls: HTTP 401: &lt;b>not \\| allowed&lt;/b> # heading" in section


@pytest.mark.parametrize("fields, warning", [
    ({"changed_at": ""}, "No change date was recorded"),
    ({"changed_at": "last week"}, "isn't a date the tool can read"),
    ({"changed_at": "2027-01-10"}, "dated before Baseline 2 finished"),
    ({"changed_at": "2027-01-21"}, "dated after the After run started"),
    ({"changed_at": "2027-01-20T12:00:00-08:00"}, "dated after the After run started"),
])
def test_timeline_problems_are_shown_but_do_not_change_the_result(runs, fields, warning):
    fill_in(runs, **fields)
    comparison = compare.load(runs)
    assert any(warning in w for w in comparison.warnings) and comparison.engines[0].outcome == CHANGE
    assert warning in report.comparison_to_markdown(comparison)


def test_timing_of_the_runs_is_checked(runs):
    assert compare.load(runs).warnings == []
    edit(runs, "baseline-2", lambda d: d.update(started_at="2027-01-10T17:00:00Z"))
    assert "less than 7 days" in compare.load(runs).warnings[0]
    edit(runs, "baseline-2", lambda d: d.update(started_at="2027-01-03T17:00:00Z"))
    assert "weren't made in order" in compare.load(runs).warnings[0]
    edit(runs, "baseline-2", lambda d: d.update(started_at="2027-01-11T17:00:00Z"))
    edit(runs, "after", lambda d: d.update(started_at="2027-02-03T17:00:00Z"))
    assert "more than 21 days" in compare.load(runs).warnings[0]


def test_evidence_added_after_the_after_run_counts_but_is_flagged(runs):
    edit(runs, "after", lambda d: d["change"].update(seen_evidence=""))
    comparison = compare.load(runs)
    assert comparison.engines[0].outcome == CHANGE
    assert "written down after the After run" in comparison.warnings[0]


def test_runs_saved_by_proof_test_can_be_compared(tmp_path):
    """The real storage code writes everything compare needs."""
    shutil.copy(FIXTURE / "prompts.yaml", tmp_path)
    compare_runs.make_runs(tmp_path, {n: [{}, {}, {"returned": "another"} if n == "openai" else {}] for n in compare_runs.MODELS})
    assert results(tmp_path) == {"openai": MODEL_CHANGED, "anthropic": NO_CHANGE, "perplexity": NO_CHANGE}
    assert config.load(tmp_path / "prompts.yaml").config_hash == compare.load(tmp_path).phases[0]["config_hash"]
