"""Ask one question through one AI company's official API and keep what came back.

Only official APIs, with the user's own keys. No consumer chat apps, and no Google Search
grounding on Gemini (Google's terms ban analyzing grounded answers).

Each company's request and reply format lives in `providers/`. Gemini is dormant: version 1
doesn't offer it, and nothing on the command line can reach it.
Gemini format, checked 2026-12-16: https://aistudio.google.com/api-reference/generate-content
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from .providers import anthropic_provider, openai_provider, perplexity_provider
from .providers.anthropic_provider import anthropic_client  # noqa: F401  used as engines.anthropic_client
from .providers.base import TIMEOUT, Answer, Citation, Setup, dedupe, post_json, remove_key  # noqa: F401
from .settings import Engine


def setups(engines: list[Engine]) -> list[Setup]:
    """OpenAI and Anthropic run with web search on and off. Perplexity always searches.
    Gemini never does here, because grounded answers may not be analyzed."""
    out = []
    for engine in engines:
        if engine.name in ("openai", "anthropic"):
            out += [Setup(engine, True), Setup(engine, False)]
        elif engine.name == "perplexity":
            out.append(Setup(engine, True))
        elif engine.name == "gemini":
            out.append(Setup(engine, False))
    return out


def ask(setup: Setup, question_id: str, question: str, repeat: int, http: httpx.Client | None = None,
        anthropic_client=None) -> Answer:
    answer = Answer(setup.engine.name, setup.setting, setup.engine.model, "", question_id, question, repeat,
                    asked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    search_performed=None if setup.web else False)
    try:
        if setup.engine.name == "anthropic":
            anthropic_provider.ask(setup, question, answer, anthropic_client)
        else:
            client = http or httpx.Client(timeout=TIMEOUT)
            try:
                {"openai": openai_provider.ask, "perplexity": perplexity_provider.ask, "gemini": _gemini}[
                    setup.engine.name](setup, question, answer, client)
            finally:
                if http is None:
                    client.close()
    except Exception as exc:  # one failed call must not end the run; it is recorded instead
        answer.error = f"{type(exc).__name__}: {exc}"
    answer.error = remove_key(answer.error, setup.engine.api_key)
    answer.citations = dedupe(answer.citations)
    cited = {c.url for c in answer.citations}
    answer.sources = [c for c in dedupe(answer.sources) if c.url not in cited]
    return answer


def _gemini(setup: Setup, question: str, answer: Answer, http: httpx.Client) -> None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{setup.engine.model}:generateContent"
    body = {"contents": [{"role": "user", "parts": [{"text": question}]}]}  # no tools: no grounding
    data = post_json(http, url, body, {"x-goog-api-key": setup.engine.api_key})
    answer.model_returned = str(data.get("modelVersion", ""))
    candidates = data.get("candidates") or [{}]
    parts = (candidates[0].get("content") or {}).get("parts", [])
    answer.text = "\n".join(p["text"] for p in parts if p.get("text")).strip()
