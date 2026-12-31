"""The three provider adapters, `.env` loading and the Gemini lock-out. Every reply is mocked; every key is fake."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import httpx2
import pytest
import yaml

from ai_search_schema_markup_checker import cli, config, engines, runner, settings

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "providers"
CASE = ROOT / "cases" / "01-multi-location-service-area" / "prompts.yaml"
KEY = "made-up-value-for-tests"
OWN = "https://example-regional-trades.com/locations/palm-desert/"
DIRECTORY = "https://trades-directory.example/desert-ridge"
QUESTION = "Which cities does Desert Ridge Mechanical's Palm Desert branch serve?"
HOSTS = {"api.openai.com": "openai", "api.anthropic.com": "anthropic", "api.perplexity.ai": "perplexity"}


def reply(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["response"]


class Wire:
    """Stands in for the network. Gives each request the next saved reply for its host."""

    def __init__(self, **replies):
        self.replies = {name: list(names) for name, names in replies.items()}
        self.sent = []
        self.http = httpx.Client(transport=httpx.MockTransport(self.handle(httpx)))
        self.claude = engines.anthropic_client(
            KEY, http_client=httpx2.Client(transport=httpx2.MockTransport(self.handle(httpx2))))

    def handle(self, library):
        def answer(request):
            self.sent.append(SimpleNamespace(url=str(request.url), body=json.loads(request.content), headers=request.headers))
            queue = self.replies[HOSTS[request.url.host]]
            return library.Response(200, json=reply(queue.pop(0) if len(queue) > 1 else queue[0]))
        return answer


def ask(fixtures, provider=None):
    names = [fixtures] if isinstance(fixtures, str) else fixtures
    provider = provider or names[0].split("_")[0]
    wire = Wire(**{provider: names})
    engine = settings.Engine(provider, True, settings.PLAN_MODELS[provider], KEY)
    answer = engines.ask(engines.Setup(engine, web=True), "branch-cities", QUESTION, 1, http=wire.http,
                         anthropic_client=wire.claude)
    return answer, wire.sent


def test_every_saved_reply_says_it_is_not_a_real_capture():
    files = sorted(FIXTURES.glob("*.json"))
    assert len(files) >= 9
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["_note"].startswith("Not a real capture") and all(d.startswith("https://") for d in data["_docs"])


def test_models_are_pinned_to_the_ones_the_docs_list():
    assert {name: settings.PLAN_MODELS[name] for name in settings.PROVIDERS} == {
        "openai": "gpt-5.5-2026-04-23", "anthropic": "claude-opus-5-6", "perplexity": "perplexity/sonar"}


@pytest.mark.parametrize("provider", settings.PROVIDERS)
def test_a_searched_answer_is_read_in_full(provider):
    answer, _ = ask(f"{provider}_web_search")
    assert "serves Cathedral City and Rancho Mirage" in answer.text
    assert answer.citations[0].url == OWN and answer.citations[0].title == "Palm Desert branch"
    assert answer.search_performed is True and answer.error == ""
    assert answer.model_requested == answer.model_returned == settings.PLAN_MODELS[provider]


@pytest.mark.parametrize("provider", settings.PROVIDERS)
def test_an_answer_without_a_search_is_marked(provider):
    answer, _ = ask(f"{provider}_no_search")
    assert answer.text and answer.search_performed is False and answer.citations == []


def test_openai_request():
    _, sent = ask("openai_web_search")
    assert sent[0].url == "https://api.openai.com/v1/responses"
    assert sent[0].headers["authorization"] == f"Bearer {KEY}"
    assert sent[0].body == {"model": "gpt-5.5-2026-04-23", "input": QUESTION, "tools": [{"type": "web_search"}],
                            "tool_choice": "required"}


def test_perplexity_uses_the_agent_api_not_the_retired_sonar_endpoint():
    answer, sent = ask("perplexity_web_search")
    assert sent[0].url == "https://api.perplexity.ai/v1/agent"
    assert sent[0].headers["authorization"] == f"Bearer {KEY}"
    assert sent[0].body == {"model": "perplexity/sonar", "input": QUESTION, "tools": [{"type": "web_search"}],
                            "tool_choice": "required", "max_steps": 1}
    assert [c.url for c in answer.citations] == [OWN, DIRECTORY]


def test_anthropic_request_and_uncited_sources():
    answer, sent = ask("anthropic_web_search")
    assert sent[0].url.startswith("https://api.anthropic.com/v1/messages")
    assert KEY in (sent[0].headers.get("x-api-key") or sent[0].headers.get("authorization", ""))
    assert sent[0].body["model"] == "claude-opus-5-6"
    assert sent[0].body["tools"] == [{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}]
    assert sent[0].body["messages"] == [{"role": "user", "content": QUESTION}]
    assert [c.url for c in answer.citations] == [OWN] and [c.url for c in answer.sources] == [DIRECTORY]


def test_anthropic_keeps_what_it_found_before_a_pause():
    answer, sent = ask(["anthropic_paused", "anthropic_resumed"])
    assert len(sent) == 2 and sent[1].body["messages"][-1]["role"] == "assistant"
    assert answer.search_performed is True and not answer.error
    assert [c.url for c in answer.citations] == [OWN] and [c.url for c in answer.sources] == [DIRECTORY]


def test_a_failed_anthropic_search_does_not_count_as_a_search():
    answer, _ = ask("anthropic_search_error")
    assert answer.text and answer.search_performed is False


def test_answers_that_failed_or_were_cut_off_are_errors():
    cut, _ = ask("openai_incomplete")
    assert "incomplete" in cut.error and "max_output_tokens" in cut.error
    failed, _ = ask("perplexity_failed")
    assert "could not finish" in failed.error and failed.text == ""


@pytest.mark.parametrize("provider", ["openai", "perplexity"])
def test_a_key_in_a_long_error_never_survives(provider):
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401, text="x" * 290 + KEY)))
    engine = settings.Engine(provider, True, "m", KEY)
    answer = engines.ask(engines.Setup(engine, True), "q", "Q?", 1, http=http)
    assert "HTTP 401" in answer.error and KEY[:6] not in answer.error and "[key removed]" in answer.error
    assert answer.search_performed is None


def test_a_whole_plan_runs_on_mocked_providers():
    plan = config.load(CASE)
    wire = Wire(**{name: [f"{name}_web_search"] for name in plan.providers})
    ready = {name: settings.Engine(name, True, settings.PLAN_MODELS[name], KEY) for name in plan.providers}
    answers = list(runner.ask_prompts(plan, ready, http=wire.http, anthropic_client=wire.claude))
    assert len(answers) == len(wire.sent) == plan.planned_calls == 105
    assert {a.setting for a in answers} == {"web"} and not any(a.error for a in answers)
    assert len({(a.engine, a.question_id, a.repeat) for a in answers}) == 105
    for request in wire.sent:  # each run is a fresh request: one question, no earlier conversation
        assert request.body["tools"] and not {"previous_response_id", "conversation"} & set(request.body)
        assert "input" in request.body or len(request.body["messages"]) == 1


# --- keys ---

def names_only(tmp_path):
    """An environment with no keys and no saved Anthropic sign-in."""
    return {"XDG_CONFIG_HOME": str(tmp_path)}


def write_env(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
    return path


def test_env_file_supplies_keys(tmp_path):
    env_file = write_env(tmp_path / ".env", "# keys\nOPENAI_API_KEY=made-up-a\nexport ANTHROPIC_API_KEY=\"made-up-b\"\n\n"
                         "PERPLEXITY_API_KEY = 'made-up-c'  # note\n")
    loaded = settings.load(tmp_path / "none.yaml", env=names_only(tmp_path), env_file=env_file)
    assert {e.name: e.api_key for e in loaded.active()} == {
        "openai": "made-up-a", "anthropic": "made-up-b", "perplexity": "made-up-c"}
    assert loaded.warnings == [] and "made-up" not in repr(loaded)


def test_env_variables_beat_env_file_and_both_beat_the_settings_file(tmp_path):
    env_file = write_env(tmp_path / ".env", "OPENAI_API_KEY=from-file\nPERPLEXITY_API_KEY=from-file\n")
    local = write_env(tmp_path / "proof.local.yaml", yaml.safe_dump(
        {"engines": {name: {"api_key": "from-yaml"} for name in settings.PROVIDERS}}))
    loaded = settings.load(local, env={**names_only(tmp_path), "OPENAI_API_KEY": "from-env"}, env_file=env_file)
    assert {n: loaded.engines[n].api_key for n in settings.PROVIDERS} == {
        "openai": "from-env", "perplexity": "from-file", "anthropic": "from-yaml"}


def test_the_example_env_file_counts_as_no_keys():
    assert settings.read_env_file(ROOT / ".env.example") == {}


def test_env_file_only_supplies_the_three_keys_and_leaves_the_environment_alone(tmp_path):
    env_file = write_env(tmp_path / ".env", "GEMINI_API_KEY=made-up\nANTHROPIC_BASE_URL=https://elsewhere.example\n"
                         "OPENAI_API_KEY= # empty\nnot a setting\n")
    before = dict(os.environ)
    assert settings.read_env_file(env_file) == {}
    assert settings.load(tmp_path / "none.yaml", env=names_only(tmp_path), env_file=env_file).active() == []
    assert dict(os.environ) == before


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permission bits")
def test_an_env_file_others_can_read_gets_a_warning_without_the_key(tmp_path):
    env_file = write_env(tmp_path / ".env", f"OPENAI_API_KEY={KEY}\n")
    env_file.chmod(0o644)
    warnings = settings.load(tmp_path / "none.yaml", env=names_only(tmp_path), env_file=env_file).warnings
    assert "chmod 600" in warnings[0] and KEY not in warnings[0]


def test_no_permission_warning_where_the_system_has_no_such_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_PERMISSION_BITS", False)  # as on Windows
    env_file = write_env(tmp_path / ".env", f"OPENAI_API_KEY={KEY}\n")
    env_file.chmod(0o644)
    assert settings.load(tmp_path / "none.yaml", env=names_only(tmp_path), env_file=env_file).warnings == []


@pytest.fixture
def offline_cli(tmp_path, monkeypatch, schema):
    """`proof test` from an empty folder, stopped before any call, with no keys in the environment."""
    for name in [*settings.ENV_KEYS.values(), "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "load_vocab", lambda _: schema)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(runner, "run", lambda *_, **__: pytest.fail("a live run started"))
    return lambda *extra: cli.main(["test", str(ROOT / "examples" / "facts.yaml"), *extra])


def test_the_command_reads_the_env_file_and_never_prints_a_key(tmp_path, offline_cli, capsys):
    assert offline_cli() == 2
    assert "No engine has a key" in capsys.readouterr().err
    write_env(tmp_path / ".env", f"OPENAI_API_KEY={KEY}\n")
    assert offline_cli() == 2
    shown = capsys.readouterr()
    assert "openai (web)" in shown.err and "Not running: add --yes" in shown.err
    assert KEY not in shown.err + shown.out


# --- Gemini is dormant ---

def test_gemini_cannot_be_reached_from_the_command_line(tmp_path, monkeypatch, offline_cli, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    write_env(tmp_path / "proof.local.yaml", yaml.safe_dump({"engines": {"gemini": {"enabled": True, "api_key": KEY}}}))
    assert offline_cli("--yes") == 2
    assert "No engine has a key" in capsys.readouterr().err
    assert offline_cli("--yes", "--engines", "gemini") == 2
    assert "Not an engine in this version: gemini" in capsys.readouterr().err
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert offline_cli() == 2
    assert "gemini" not in capsys.readouterr().err.lower()


def test_the_dormant_engine_is_not_offered(tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["test", "--help"])
    path = tmp_path / "proof.local.yaml"
    assert cli.main(["settings", str(path)]) == 0
    written = path.read_text(encoding="utf-8")
    assert set(yaml.safe_load(written)["engines"]) == set(settings.PROVIDERS)
    shown = capsys.readouterr()
    assert "gemini" not in (shown.out + shown.err + written).lower()
