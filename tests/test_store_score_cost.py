"""Saving, scoring and the cost guard for `proof test --config`. Every reply is mocked; every key is fake."""

import csv
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import httpx
import httpx2
import pytest

from ai_search_schema_markup_checker import cli, config, cost, engines, runner, score, scoring, settings, store
from ai_search_schema_markup_checker.providers.base import Answer, Citation

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "providers"
CASE = ROOT / "cases" / "01-multi-location-service-area" / "prompts.yaml"
KEYS = {"openai": "made-up-openai-value", "anthropic": "made-up-anthropic-value", "perplexity": "made-up-perplexity-value"}
HOSTS = {"api.openai.com": "openai", "api.anthropic.com": "anthropic", "api.perplexity.ai": "perplexity"}
OWN = "example-regional-trades.com"


class Bench:
    """A folder with a copy of case 01, fake keys, and a stand-in for the network."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.plan = folder / "prompts.yaml"
        self.replies: dict = {name: f"{name}_web_search" for name in HOSTS.values()}
        self.sent: list = []
        self.stop_after = None

    def handle(self, library):
        def answer(request):
            if self.stop_after is not None and len(self.sent) >= self.stop_after:
                raise KeyboardInterrupt
            name = HOSTS[request.url.host]
            self.sent.append(SimpleNamespace(engine=name, body=json.loads(request.content), headers=request.headers))
            wanted = self.replies[name]
            if callable(wanted):
                status, body = wanted()
                return library.Response(status, text=body)
            return library.Response(200, json=json.loads((FIXTURES / f"{wanted}.json").read_text())["response"])
        return answer

    def run(self, *extra: str, label="baseline-1") -> int:
        return cli.main(["test", "--config", str(self.plan), "--label", label, *extra])

    def results(self, label="baseline-1") -> dict:
        return json.loads((self.folder / label / "results.json").read_text(encoding="utf-8"))

    def rows(self, label="baseline-1") -> list[dict]:
        with (self.folder / label / "results.csv").open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))


@pytest.fixture
def bench(tmp_path, monkeypatch):
    for name in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, key in KEYS.items():
        monkeypatch.setenv(settings.ENV_KEYS[name], key)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("asked for confirmation"))
    folder = tmp_path / "round-1"
    folder.mkdir()
    shutil.copy(CASE, folder / "prompts.yaml")
    b = Bench(folder)
    real_client, real_claude = httpx.Client, engines.anthropic_client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(b.handle(httpx)), **kw))
    monkeypatch.setattr(engines, "anthropic_client", lambda key="": real_claude(
        key, http_client=httpx2.Client(transport=httpx2.MockTransport(b.handle(httpx2)))))
    monkeypatch.setattr("time.sleep", lambda _: None)
    return b


# --- the whole flow ---

def test_a_complete_run(bench, monkeypatch, capsys):
    for name in ("score_answer", "estimate_text"):
        monkeypatch.setattr(runner, name, lambda *_, **__: pytest.fail("the AI judge's path was used"))
    monkeypatch.setattr("builtins.input", lambda *_: "yes")
    assert bench.run("--max-calls", "105") == 0
    shown = capsys.readouterr()
    assert "Planned calls: 105" in shown.err and "Estimated cost: $" in shown.err and "Done. 105 of 105" in shown.err

    data = bench.results()
    assert (data["status"], data["saved_calls"], data["label"]) == ("complete", 105, "baseline-1") and data["finished_at"]
    assert data["config_hash"] == config.load(CASE).config_hash and data["protocol_version"]
    assert data["models"] == settings.PLAN_MODELS and data["ai_judge"] is False
    assert len(list((bench.folder / "baseline-1" / "raw").iterdir())) == 105
    raw = json.loads((bench.folder / "baseline-1" / "raw" / "openai-branch-cities-1.json").read_text())
    assert raw["replies"] == [json.loads((FIXTURES / "openai_web_search.json").read_text())["response"]]

    rows = bench.rows()
    assert len(rows) == 105 and list(rows[0]) == store.COLUMNS
    first = rows[0]
    assert (first["provider"], first["prompt_id"], first["run"], first["role"]) == ("openai", "branch-cities", "1", "test")
    assert (first["expected_citation"], first["expected_fact"], first["search_ran"]) == ("yes", "yes", "yes")
    assert {(r["accuracy"], r["judged_by"], r["run_status"]) for r in rows} == {("", "human", "complete")}
    assert {(r["accuracy"], r["judged_by"]) for r in data["results"]} == {("", "human")}
    assert not list(bench.folder.rglob("*.part"))


def test_config_runs_use_no_judge_and_no_backup_model(bench, monkeypatch):
    for name in [n for n, item in vars(scoring).items() if getattr(item, "__module__", "") == scoring.__name__]:
        monkeypatch.setattr(scoring, name, lambda *_, **__: pytest.fail("the AI judge was used"))
    assert bench.run("--yes") == 0
    claude = [s for s in bench.sent if s.engine == "anthropic"]
    assert len(claude) == 35 and len(bench.sent) == 105
    for request in claude:
        assert "fallbacks" not in request.body and "fallback" not in request.headers.get("anthropic-beta", "")
        assert request.body["model"] == settings.PLAN_MODELS["anthropic"] and "tools" in request.body


def test_the_settings_file_cannot_change_the_pinned_models(bench):
    Path("proof.local.yaml").write_text("engines:\n  openai: {enabled: true, model: another-model}\n")
    assert bench.run("--yes") == 0
    assert {s.body["model"] for s in bench.sent} == set(settings.PLAN_MODELS.values())


def test_a_failed_engine_shows_no_data_never_zero(bench, capsys):
    bench.replies["perplexity"] = lambda: (401, "not allowed")
    assert bench.run("--yes") == 0
    out = capsys.readouterr().out
    assert "perplexity: no data (35 failed or empty calls, 35 planned)" in out
    summary = bench.results()["summary"]
    assert summary["perplexity"]["status"] == "no data" and summary["perplexity"]["no_data_calls"] == 35
    assert summary["perplexity"]["search_ran"]["test"]["expected_citation"] == "no data"
    assert summary["openai"]["status"] == "ok" and summary["openai"]["answers"] == 35
    failed = [r for r in bench.rows() if r["provider"] == "perplexity"]
    assert len(failed) == 35 and all("HTTP 401" in r["error"] for r in failed)
    for column in ("status", "search_ran", "expected_citation", "expected_fact", "facts_found"):
        assert {r[column] for r in failed} == {"no data"}


def test_a_reused_label_stops_before_the_question_and_any_call(bench, capsys):
    assert bench.run("--yes") == 0
    before = {p: p.read_bytes() for p in bench.folder.rglob("*") if p.is_file()}
    sent = len(bench.sent)
    capsys.readouterr()
    assert bench.run() == 2 and bench.run("--yes") == 2
    assert "baseline-1 is already used" in capsys.readouterr().err
    assert len(bench.sent) == sent and {p: p.read_bytes() for p in bench.folder.rglob("*") if p.is_file()} == before


def test_even_an_empty_label_folder_counts_as_used(bench):
    (bench.folder / "baseline-1").mkdir()
    assert bench.run("--yes") == 2 and bench.sent == []


def test_the_store_itself_refuses_a_used_folder(tmp_path):
    (tmp_path / "x").mkdir()
    with pytest.raises(FileExistsError):
        store.RunFolder(tmp_path, "x", config.load(CASE), {}, {}, [], "0")


@pytest.mark.parametrize("label", ["../out", "Baseline 1", "a/b", "", "."])
def test_a_label_that_is_not_a_plain_name_is_refused(bench, label):
    try:
        assert bench.run("--yes", label=label) == 2
    except SystemExit as stopped:
        assert stopped.code == 2
    assert bench.sent == []


def test_over_max_calls_is_refused_with_no_keys_and_nothing_sent(bench, monkeypatch, capsys):
    for name in KEYS:
        monkeypatch.delenv(settings.ENV_KEYS[name])
    assert bench.run("--max-calls", "10", "--yes") == 2
    shown = capsys.readouterr().err
    assert "Estimated cost" in shown and "Planned calls (105) exceed --max-calls (10). No calls made." in shown
    assert bench.sent == [] and not (bench.folder / "baseline-1").exists()


def test_the_limit_in_the_plan_counts_too(bench, capsys):
    bench.plan.write_text(bench.plan.read_text().replace("max_calls: 110", "max_calls: 104"))
    assert bench.run("--max-calls", "500", "--yes") == 2
    assert "exceed max_calls in the test plan (104)" in capsys.readouterr().err and bench.sent == []


@pytest.mark.parametrize("typed", ["y", "YES", "no", "", "yes please", EOFError, KeyboardInterrupt])
def test_anything_but_yes_stops(bench, monkeypatch, capsys, typed):
    def answer(*_):
        if isinstance(typed, str):
            return typed
        raise typed
    monkeypatch.setattr("builtins.input", answer)
    assert bench.run() == 1
    assert "No calls made" in capsys.readouterr().err
    assert bench.sent == [] and not (bench.folder / "baseline-1").exists()


def test_no_terminal_and_a_missing_key_both_stop(bench, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    assert bench.run() == 2 and "add --yes" in capsys.readouterr().err
    monkeypatch.delenv("PERPLEXITY_API_KEY")
    assert bench.run("--yes") == 2 and "No key for perplexity" in capsys.readouterr().err
    assert bench.sent == []


def test_an_interrupted_run_keeps_its_answers_and_says_so(bench, capsys):
    bench.stop_after = 4
    assert bench.run("--yes") == 1
    shown = capsys.readouterr().err
    assert "INCOMPLETE RUN" in shown and "4 of 105" in shown and "Done." not in shown
    data = bench.results()
    assert (data["status"], data["saved_calls"], data["finished_at"]) == ("incomplete", 4, None)
    assert len(bench.rows()) == 4 and {r["run_status"] for r in bench.rows()} == {"incomplete"}
    assert len(list((bench.folder / "baseline-1" / "raw").iterdir())) == 4
    bench.stop_after = None
    assert bench.run("--yes") == 2 and len(bench.sent) == 4


def test_a_full_disk_is_an_incomplete_run(bench, monkeypatch, capsys):
    add = store.RunFolder.add

    def fails_later(self, prompt, answer):
        if len(self.rows) == 3:
            raise OSError(28, "No space left on device")
        add(self, prompt, answer)

    monkeypatch.setattr(store.RunFolder, "add", fails_later)
    assert bench.run("--yes") == 1
    assert "No space left on device" in capsys.readouterr().err and bench.results()["saved_calls"] == 3


def test_no_key_is_ever_saved_or_shown(bench, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "made-up-token-value")
    every = [*KEYS.values(), "made-up-token-value"]
    good = json.loads((FIXTURES / "openai_web_search.json").read_text())["response"]
    good["echo"] = {"keys": every, every[0]: "as a name"}
    text = json.dumps(good).replace("serves Cathedral City", f"{' '.join(every)} serves Cathedral City")
    bench.replies["openai"] = lambda: (200, text)
    bench.replies["perplexity"] = lambda: (401, f"bad key {' '.join(every)} or sk-abcd1234****wxyz")
    bench.replies["anthropic"] = lambda: (401, json.dumps({"error": {"message": " ".join(every)}}))
    assert bench.run("--yes") == 0
    shown = capsys.readouterr()
    files = [p for p in (bench.folder / "baseline-1").rglob("*") if p.is_file()]
    saved = "".join(p.read_text(encoding="utf-8") for p in files)
    assert len(files) == 107 and "[key removed]" in saved
    for secret in [*every, "abcd1234", "wxyz"]:
        assert secret not in saved and secret not in shown.out + shown.err


def test_the_older_path_honors_max_calls_too(monkeypatch, bench, capsys):
    monkeypatch.setattr(runner, "run", lambda *_, **__: pytest.fail("a live run started"))
    facts = str(ROOT / "examples" / "facts.yaml")
    assert cli.main(["test", facts, "--max-calls", "1", "--yes"]) == 2
    assert "exceed --max-calls (1). No calls made." in capsys.readouterr().err


# --- scoring ---

def prompt(kind="named", facts=("Cathedral City",), sources=("example.com/locations/",)):
    return config.Prompt("q", kind, "test", "Q?", list(facts), list(sources))


def answer(text="Serves cathedral CITY.", urls=(), searched=True, error=""):
    return Answer("openai", "web", "m", "m", "q", "Q?", 1, text=text, citations=[Citation(u) for u in urls],
                  search_performed=searched, error=error)


@pytest.mark.parametrize("url, expected, match", [
    ("https://www.example.com/a?utm_source=openai", "example.com", True),
    ("https://blog.example.com/", "example.com", True),
    ("https://notexample.com/", "example.com", False),
    ("https://example.com.evil.test/", "example.com", False),
    ("https://evil.test/example.com", "example.com", False),
    ("http://www.example.com/locations", "https://example.com/locations/", True),
    ("https://example.com/locations/?utm_source=x#top", "https://example.com/locations/", True),
    ("https://example.com/locations/indio/", "https://example.com/locations/", False),
    ("https://example.com/p?id=2", "https://example.com/p?id=1", False),
    ("not a url", "example.com", False), ("https://[broken", "example.com", False), ("", "example.com", False),
])
def test_expected_citation(url, expected, match):
    assert score.cites(url, expected) is match


def test_facts_match_whatever_the_case_and_every_one_is_needed():
    assert score.score(prompt(), answer())["expected_fact"] is True
    both = score.score(prompt(facts=("Cathedral City", "Indio")), answer())
    assert both["expected_fact"] is False
    assert both["facts"] == [{"fact": "Cathedral City", "found": True}, {"fact": "Indio", "found": False}]


@pytest.mark.parametrize("fact, text", [
    ("Harbor's Edge", "Ask Harbor\u2019s Edge."), ("Harbor\u2019s Edge", "Ask Harbor's Edge."),
    ("Harbor's Edge", "Ask Harbor\u2018s Edge."),
    ('the "Gold" plan', "Choose the \u201cgold\u201d plan."), ("the \u201cGold\u201d plan", 'Choose the "Gold" plan.'),
    ("on-site", "They work on\u2013site."), ("on-site", "They work on\u2014site."), ("on\u2014site", "They work ON-SITE."),
    ("on\u2013site", "They work on\u2014site."), ("on-site", "They work on\u2011site."), ("on-site", "They work on\u2010site."),
])
def test_quote_and_dash_styles_match_on_both_sides(fact, text):
    assert score.score(prompt(facts=(fact,)), answer(text))["expected_fact"] is True


@pytest.mark.parametrize("fact, text", [
    ("on-site", "They work on site."), ("on-site", "They work onsite."), ("on-site", "They work on - site."),
    ("Harbor's Edge", "Ask Harbors Edge."), ("Harbor's Edge", 'Ask Harbor"s Edge.'), ("Harbor's Edge", "Ask Harbor`s Edge."),
    ("Harbor's Edge", "Ask Harbour's Edge."), ("Cathedral City", "Cathederal City"), ("Cathedral City", "Cathedral  City"),
    ("2-5", "2\u22125"),  # a minus sign isn't a dash
])
def test_a_near_miss_is_still_a_miss(fact, text):
    assert score.score(prompt(facts=(fact,)), answer(text))["expected_fact"] is False


def test_mentions_use_the_same_matching():
    unnamed = prompt("unnamed", ("Harbor's Edge",), ("harbors-edge.example",))
    assert score.score(unnamed, answer("Try Harbor\u2019s Edge."))["mention"] is True
    assert score.score(unnamed, answer("Try harbors\u2011edge.example."))["mention"] is True
    assert score.score(unnamed, answer("Try Harbors Edge."))["mention"] is False


def test_saved_answers_keep_their_own_characters(tmp_path):
    plan = config.load(CASE)
    text = "They work on\u2011site \u2014 \u201calways\u201d, says Desert Ridge\u2019s owner."
    folder = store.RunFolder(tmp_path, "x", plan, {}, {}, [], "0")
    folder.add(plan.prompts[1], answer(text))
    saved = json.loads((tmp_path / "x" / "results.json").read_text(encoding="utf-8"))["results"][0]
    assert saved["answer"] == text and saved["scores"]["expected_fact"] is True
    with (tmp_path / "x" / "results.csv").open(encoding="utf-8-sig", newline="") as f:
        assert next(csv.DictReader(f))["answer"] == text


def test_a_link_in_the_text_is_not_a_citation():
    assert score.score(prompt(), answer("See https://example.com/locations/"))["expected_citation"] is False


def test_mention_counts_only_on_unnamed_prompts():
    plan = {p.id: p for p in config.load(CASE).prompts}
    unnamed = plan["unnamed-local"]
    assert score.score(unnamed, answer("Try desert ridge mechanical."))["mention"] is True
    assert score.score(unnamed, answer(f"Try {OWN}."))["mention"] is True
    assert score.score(unnamed, answer("Try someone else."))["mention"] is False
    assert score.score(plan["branch-cities"], answer("Desert Ridge Mechanical"))["mention"] is None


@pytest.mark.parametrize("bad", [answer(""), answer("  \n"), answer("Cathedral City", error="cut off")])
def test_empty_or_failed_is_no_data(bad):
    result = score.score(prompt(), bad)
    assert result["status"] == "no data"
    assert result["expected_citation"] is None and result["expected_fact"] is None and result["search_ran"] is None


def test_answers_without_a_search_are_counted_apart(bench, capsys):
    bench.replies["openai"] = "openai_no_search"
    assert bench.run("--yes") == 0
    openai = bench.results()["summary"]["openai"]
    assert openai["search_ran"]["answers"] == 0 and openai["search_ran"]["test"]["expected_citation"] == "no data"
    assert openai["no_search_ran"]["answers"] == 35 and openai["no_search_ran"]["test"]["expected_citation"]["of"] == 25
    assert "No search ran, so these come from the model's memory: 35 answers" in capsys.readouterr().out


def test_engines_are_not_compared_and_the_counting_difference_is_recorded(bench, capsys):
    assert bench.run("--yes") == 0
    out = capsys.readouterr().out
    assert "can't be compared between engines" in out
    assert not any(sum(name in line for name in KEYS) > 1 for line in out.lower().splitlines() if " of " in line and any(c.isdigit() for c in line))
    data = bench.results()
    assert "every page its search returned" in data["citation_note"]
    assert {(r["provider"], r["citation_rule"]) for r in bench.rows()} == set(score.CITATION_RULES.items())


def test_a_spreadsheet_never_runs_an_answer_as_a_formula(tmp_path):
    plan = config.load(CASE)
    folder = store.RunFolder(tmp_path, "x", plan, {}, {}, [], "0")
    folder.add(plan.prompts[0], answer('=HYPERLINK("https://evil.test")\nline two, "quoted"'))
    with (tmp_path / "x" / "results.csv").open(encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    assert row["answer"] == '\'=HYPERLINK("https://evil.test")\nline two, "quoted"'
    assert json.loads((tmp_path / "x" / "results.json").read_text())["results"][0]["answer"].startswith("=HYPERLINK")


# --- cost ---

def test_every_price_has_a_source_and_every_pinned_model_has_a_price():
    prices = cost.load_prices()
    assert str(prices["checked"]) == "2026-12-29"
    assert set(settings.PLAN_MODELS.values()) <= set(prices["models"])
    for rates in prices["models"].values():
        assert set(rates) == {"input_per_million", "output_per_million", "search_per_thousand"}
        assert all(r["usd"] > 0 and r["source"].startswith("https://") for r in rates.values())


def test_the_estimate_includes_search_fees():
    prices = {"checked": "2026-12-29", "models": {"m": {"input_per_million": {"usd": 1}, "output_per_million": {"usd": 10},
                                                       "search_per_thousand": {"usd": 10}}},
              "per_answer": {"openai": {"low": {"searches": 1, "input_tokens": 1000, "output_tokens": 100},
                                        "high": {"searches": 2, "input_tokens": 2000, "output_tokens": 200}}}}
    result = cost.estimate({"openai": "m"}, 100, prices)
    assert (result["low"], result["high"]) == (1.2, 2.4)  # 1.00 search + 0.10 input + 0.10 output, then double
    del prices["models"]["m"]["search_per_thousand"]
    assert cost.estimate({"openai": "m"}, 100, prices)["low"] is None


def test_an_unknown_price_is_never_guessed():
    result = cost.estimate({"openai": "brand-new-model", "perplexity": "perplexity/sonar"}, 35)
    text = cost.estimate_text(result)
    assert text.splitlines()[0] == "Estimated cost: cost unknown, check provider pricing"
    assert "openai, brand-new-model: cost unknown, check provider pricing" in text and result["low"] is None
