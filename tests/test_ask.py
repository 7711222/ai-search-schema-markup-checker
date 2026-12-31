"""`proof test` end to end, with every API faked. No keys are used and nothing is billed."""

import json
import os
import re
import stat
from pathlib import Path
from types import SimpleNamespace

import httpx
import httpx as _httpx
import httpx2
import pytest
import yaml
from conftest import FakeFetcher

from ai_search_schema_markup_checker import engines, runner, settings
from ai_search_schema_markup_checker.cli import main, run_test_command
from ai_search_schema_markup_checker.facts import parse
from ai_search_schema_markup_checker.questions import facts_to_score, questions_for
from ai_search_schema_markup_checker.trace import contains_claim

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "facts.yaml"
KEY = "fake-test-key-that-must-never-be-stored"
DIRECTORY = "https://valve-directory.example/acme"
OWN = "https://acme-valve.example/about"

ANSWERS = {
    "openai": "Acme Valve Co makes industrial ball valves for water and chemical plants. It was founded in 1979.",
    "anthropic": "Acme Valve Co repairs valves in Texas.",
    "perplexity": "Acme Valve Co makes industrial ball valves and was founded in 1987 in Columbus, Ohio.",
    "gemini": "Acme Valve Co makes industrial ball valves for water plants.",
}


def judge(prompt: str) -> dict:
    """A rule-based stand-in for the judge model."""
    answer = prompt.split("Answer:\n", 1)[1].split("\n\nFacts to check", 1)[0]
    ids = re.findall(r"^- ([a-z0-9-]+): ", prompt, re.M)
    out = []
    for fact_id in ids:
        label, claim = "missing", ""
        if fact_id == "what-it-does" and "ball valves" in answer:
            label = "correct"
        elif fact_id == "what-it-does" and "repairs valves" in answer:
            label, claim = "wrong", "repairs valves in Texas"
        elif fact_id == "founded" and "1979" in answer:
            label, claim = "wrong", "founded in 1979"
        elif fact_id == "founded" and "1987" in answer:
            label = "correct"
        elif fact_id.startswith("not-") and "repairs valves" in answer:
            label, claim = "wrong", "repairs valves in Texas"
        elif fact_id == "location" and "Columbus" in answer:
            label = "correct"
        elif fact_id == "offers-industrial-ball-valves" and "ball valves" in answer:
            label = "correct"
        elif fact_id == "claim-1":
            label = "unsure"
        out.append({"id": fact_id, "label": label, "wrong_claim": claim, "reason": "test"})
    return {"facts": out}


def claude_message(text="", content=None, model="claude-opus-5-5", stop="end_turn", container=None):
    body = {"id": "msg_1", "type": "message", "role": "assistant", "model": model, "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 10},
            "content": content if content is not None else [{"type": "text", "text": text}]}
    if container:
        body["container"] = {"id": container, "expires_at": "2026-12-17T00:00:00Z"}
    return body


class FakeApis:
    """One transport that answers like OpenAI, Perplexity, Gemini and Anthropic.

    Anthropic's SDK runs on httpx2, the others on httpx, so the handler answers in the
    module of whichever request it gets."""

    def __init__(self):
        self.requests = []
        self.fail_first = set()
        self.pause_once = False

    def __call__(self, request):
        httpx = httpx2 if type(request).__module__.startswith("httpx2") else _httpx
        body = json.loads(request.content or b"{}")
        self.requests.append((str(request.url), body, dict(request.headers)))
        host = request.url.host
        if host in self.fail_first:
            self.fail_first.discard(host)
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "slow down"})
        if host == "api.openai.com":
            annotations = [{"type": "url_citation", "url": DIRECTORY, "title": "Valve directory",
                            "start_index": 0, "end_index": 5}] if body.get("tools") else []
            return httpx.Response(200, json={"model": "gpt-6.3-astra", "output": [
                {"type": "web_search_call", "id": "ws", "status": "completed"},
                {"type": "message", "content": [{"type": "output_text", "text": ANSWERS["openai"],
                                                 "annotations": annotations}]}]})
        if host == "api.perplexity.ai":
            return httpx.Response(200, json={"model": "perplexity/sonar", "status": "completed", "output": [
                {"type": "search_results", "results": [{"url": OWN, "title": "About"}]},
                {"type": "message", "content": [{"type": "output_text", "text": ANSWERS["perplexity"]}]}]})
        if host == "generativelanguage.googleapis.com":
            return httpx.Response(200, json={"modelVersion": "gemini-3.8-flash", "candidates": [
                {"content": {"parts": [{"text": ANSWERS["gemini"]}]}}]})
        if host == "api.anthropic.com":
            if body.get("system", "").startswith("You check what an AI assistant said"):
                prompt = body["messages"][0]["content"]
                return httpx.Response(200, json=claude_message(json.dumps(judge(prompt))))
            if self.pause_once and body.get("tools"):
                self.pause_once = False
                return httpx.Response(200, json=claude_message(content=[
                    {"type": "server_tool_use", "id": "srv_1", "name": "web_search", "input": {"query": "acme"}}],
                    stop="pause_turn", container="cont_1"))
            content = [{"type": "text", "text": ANSWERS["anthropic"]}]
            if body.get("tools"):
                content = [
                    {"type": "web_search_tool_result", "tool_use_id": "srv_1", "content": [
                        {"type": "web_search_result", "url": DIRECTORY, "title": "Valve directory",
                         "encrypted_content": "x", "page_age": None}]},
                    {"type": "text", "text": ANSWERS["anthropic"], "citations": [
                        {"type": "web_search_result_location", "url": DIRECTORY, "title": "Valve directory",
                         "cited_text": "repairs valves", "encrypted_index": "x"}]},
                ]
            return httpx.Response(200, json=claude_message(content=content))
        return httpx.Response(404)


@pytest.fixture
def apis():
    return FakeApis()


@pytest.fixture
def clients(apis):
    http = httpx.Client(transport=httpx.MockTransport(apis))
    claude = engines.anthropic_client(KEY, http_client=httpx2.Client(transport=httpx2.MockTransport(apis)))
    return http, claude


def all_engines(key=KEY):
    return [settings.Engine(name, True, model, key) for name, model in settings.DEFAULT_MODELS.items()]


def pages():
    return FakeFetcher({
        DIRECTORY: "<html><body><p>Acme Valve Co, founded in 1979. Acme Valve Co repairs valves in Texas.</p></body></html>",
        OWN: "<html><body><p>Acme Valve Co makes valves.</p></body></html>",
    })


def run_example(tmp_path, schema, clients, repeats=2, judge_client="same"):
    http, claude = clients
    facts = parse(yaml.safe_load(EXAMPLE.read_text()), schema)
    scored, questions, configs, calls = runner.plan(facts, all_engines(), repeats)
    folder = runner.run(facts, str(EXAMPLE), configs, questions, scored, repeats, tmp_path, pages(),
                        judge_client=claude if judge_client == "same" else judge_client,
                        judge_model="claude-opus-5-5", http=http, anthropic_client=claude)
    return folder, questions, configs, calls


def test_questions_cover_every_fact(schema):
    facts = parse(yaml.safe_load(EXAMPLE.read_text()), schema)
    scored = facts_to_score(facts)
    questions = questions_for(facts, scored, facts.questions)
    tested = {f for q in questions if not q.custom for f in q.fact_ids}
    assert tested == {f.id for f in scored}
    assert "Is Acme Valve Co the same company as Acme Valve Repair?" in [q.text for q in questions]
    assert questions[-1].custom and questions[-1].text == "Does Acme Valve Co repair valves?"


def test_setups_follow_the_terms():
    labels = [s.label for s in engines.setups(all_engines())]
    assert labels == ["openai (web)", "openai (no-web)", "anthropic (web)", "anthropic (no-web)",
                      "perplexity (web)", "gemini (no-web)"]


def test_full_run_is_stored_scored_and_traced(tmp_path, schema, clients, apis):
    folder, questions, configs, calls = run_example(tmp_path, schema, clients)
    names = {p.name for p in folder.iterdir()}
    assert names == {"run.json", "answers.jsonl", "scores.jsonl", "traces.jsonl", "report.md"}
    answers = [json.loads(line) for line in (folder / "answers.jsonl").read_text().splitlines()]
    assert len(answers) == calls == len(questions) * 2 * 6
    assert all(a["model_returned"] and a["asked_at"] for a in answers)
    openai_web = next(a for a in answers if a["engine"] == "openai" and a["setting"] == "web")
    assert openai_web["citations"] == [{"url": DIRECTORY, "title": "Valve directory"}]
    claude_web = next(a for a in answers if a["engine"] == "anthropic" and a["setting"] == "web")
    assert claude_web["citations"][0]["url"] == DIRECTORY and claude_web["sources"] == []

    traces = [json.loads(line) for line in (folder / "traces.jsonl").read_text().splitlines()]
    founded = [t for t in traces if t["fact_id"] == "founded"]
    with_web = [t for t in founded if answers[t["answer_index"]]["setting"] == "web"]
    without_web = [t for t in founded if answers[t["answer_index"]]["setting"] == "no-web"]
    # With web search, the wrong year is found on the directory page that was cited.
    assert with_web and all(t["source"] == "third party" and t["pages"] == [DIRECTORY] for t in with_web)
    # Without web search there is no page: the wrong year came from the model itself.
    assert without_web and all(t["source"] == "no source" for t in without_web)

    # The key never reaches the results.
    for path in folder.iterdir():
        assert KEY not in path.read_text()


def test_requests_match_each_vendor(tmp_path, schema, clients, apis):
    run_example(tmp_path, schema, clients, repeats=1)
    openai = [b for u, b, _ in apis.requests if "openai" in u]
    assert {"tools": [{"type": "web_search"}], "tool_choice": "required"}.items() <= openai[0].items()
    assert "tools" not in openai[-1]
    perplexity = next(b for u, b, _ in apis.requests if "perplexity" in u)
    assert perplexity["model"] == "perplexity/sonar" and perplexity["tools"] == [{"type": "web_search"}]
    gemini_url, gemini, gemini_headers = next(r for r in apis.requests if "googleapis" in r[0])
    assert "tools" not in gemini and gemini_url.endswith("/models/gemini-3.8-flash:generateContent")
    assert gemini_headers["x-goog-api-key"] == KEY
    claude = [b for u, b, _ in apis.requests if "anthropic" in u and "system" not in b]
    assert claude[0]["tools"][0]["type"] == "web_search_20260318"
    assert claude[0]["fallbacks"] == "default" and claude[0]["model"] == "claude-opus-5-5"
    judge_call = next(b for u, b, _ in apis.requests if "anthropic" in u and "system" in b)
    assert judge_call["output_config"]["format"]["type"] == "json_schema"


def test_report_shows_rates_ranges_and_denominator(tmp_path, schema, clients):
    folder, questions, configs, calls = run_example(tmp_path, schema, clients)
    report = (folder / "report.md").read_text(encoding="utf-8")
    assert f"= **{calls} answers**" in report
    assert "| Founding year | 4 | 8 | 6 | 0 | 4 of 18 | 0/4 to 4/4 |" in report
    assert "| Claim 1 | 0 | 0 | 0 | 24 | needs a person |  |" in report  # unsure isn't counted as wrong
    assert ("- **Founding year**, openai (web), 4 answers (asked: Does Acme Valve Co repair valves?; "
            "When was Acme Valve Co founded?). The AI said: \"founded in 1979\". Source: **third party** — "
            "[valve-directory.example](https://valve-directory.example/acme).") in report
    assert "Source: **no source**" in report
    assert "Answers quoted as wrong are the AI tool's errors" in report
    assert "can differ" in report  # API answers vs the apps
    assert "Cited: [Valve directory](https://valve-directory.example/acme)" in report
    assert "fact checks are marked unsure" in report


def test_custom_question_does_not_count_missing(tmp_path, schema, clients):
    folder, *_ = run_example(tmp_path, schema, clients, repeats=1)
    scores = [json.loads(line) for line in (folder / "scores.jsonl").read_text().splitlines()]
    custom = [s for s in scores if s["question_id"].startswith("custom-")]
    assert custom and all(s["label"] != "missing" for s in custom)


def test_without_a_judge_everything_goes_to_a_person(tmp_path, schema, clients):
    folder, *_ = run_example(tmp_path, schema, clients, repeats=1, judge_client=None)
    scores = [json.loads(line) for line in (folder / "scores.jsonl").read_text().splitlines()]
    assert scores and {s["label"] for s in scores} == {"unsure"}


def test_pause_turn_is_resumed_with_the_container(schema, clients, apis):
    http, claude = clients
    apis.pause_once = True
    setup = engines.Setup(all_engines()[1], web=True)
    answer = engines.ask(setup, "what", "What does Acme Valve Co do?", 1, anthropic_client=claude)
    assert answer.text == ANSWERS["anthropic"] and not answer.error
    claude_calls = [b for u, b, _ in apis.requests if "anthropic" in u]
    assert len(claude_calls) == 2
    assert claude_calls[1]["container"] == "cont_1"
    assert claude_calls[1]["messages"][-1]["role"] == "assistant"


def test_rate_limit_is_retried(clients, apis):
    http, _ = clients
    apis.fail_first.add("api.openai.com")
    answer = engines.ask(engines.Setup(all_engines()[0], web=False), "what", "Q?", 1, http=http)
    assert answer.text and not answer.error
    assert sum(1 for u, *_ in apis.requests if "openai" in u) == 2


def test_failed_call_is_recorded_without_the_key():
    def broken(request):
        return httpx.Response(401, text=f"bad key {KEY}")
    http = httpx.Client(transport=httpx.MockTransport(broken))
    answer = engines.ask(engines.Setup(all_engines()[0], web=False), "what", "Q?", 1, http=http)
    assert "HTTP 401" in answer.error and KEY not in answer.error


def test_settings_from_env_and_file(tmp_path):
    empty = settings.load(tmp_path / "none.yaml", env={"OPENAI_API_KEY": "k1", "XDG_CONFIG_HOME": str(tmp_path)})
    assert [e.name for e in empty.active()] == ["openai"]
    assert "k1" not in repr(empty)
    path = tmp_path / "proof.local.yaml"
    assert settings.write_template(path)
    if os.name != "nt":  # Windows has no such permission bits
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert not settings.write_template(path)
    data = yaml.safe_load(path.read_text())
    data["engines"]["gemini"]["api_key"] = "g1"
    data["engines"]["gemini"]["model"] = "gemini-3.6-flash"
    data["repeats"] = 5
    path.write_text(yaml.safe_dump(data))
    os.chmod(path, 0o644)
    loaded = settings.load(path, env={"XDG_CONFIG_HOME": str(tmp_path)})
    assert [e.name for e in loaded.active()] == ["gemini"] and loaded.engines["gemini"].model == "gemini-3.6-flash"
    assert loaded.repeats == 5
    if os.name != "nt":  # Windows has no such permission bits, so there is nothing to warn about
        assert loaded.warnings and "chmod 600" in loaded.warnings[0]


def test_nothing_is_sent_without_confirmation(tmp_path, monkeypatch, apis, clients):
    http, claude = clients
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    args = SimpleNamespace(facts=str(EXAMPLE), settings=str(tmp_path / "none.yaml"), repeats=1, engines="openai",
                           out=str(tmp_path / "runs"), yes=False, vocab=None)
    assert run_test_command(args, http=http, judge_client=claude, fetcher=pages()) == 2
    assert apis.requests == []
    args.yes = True
    assert run_test_command(args, http=http, judge_client=claude, fetcher=pages()) == 0
    assert any("openai" in u for u, *_ in apis.requests)
    folder = next((tmp_path / "runs").iterdir())
    assert main(["report", str(folder)]) == 0


def test_claim_matching():
    page = "Acme Valve Co was founded in 1979 in Akron. It repairs valves in Texas."
    assert contains_claim(page, "founded in 1979")
    assert contains_claim(page, "Acme repairs valves in Texas")  # every distinctive word is there
    assert not contains_claim(page, "founded in 1987")


def test_secret_check_blocks_keys_and_local_files(tmp_path):
    import subprocess
    import sys
    leak = tmp_path / "notes.md"
    leak.write_text("key: sk-ant-api03-" + "a" * 40 + "\n")
    local = tmp_path / "proof.local.yaml"
    local.write_text("engines: {}\n")
    clean = tmp_path / "ok.md"
    clean.write_text("no secrets here\n")
    script = ROOT / "scripts" / "check_secrets.py"
    blocked = subprocess.run([sys.executable, str(script), str(leak), str(local)], capture_output=True, text=True)
    assert blocked.returncode == 1 and "Anthropic key" in blocked.stderr and "local settings" in blocked.stderr
    assert subprocess.run([sys.executable, str(script), str(clean)]).returncode == 0
