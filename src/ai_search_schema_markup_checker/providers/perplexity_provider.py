"""Perplexity, through the Agent API.

This replaces Sonar chat completions, which Perplexity stopped supporting on 2026-09-27.
Docs, checked 2026-12-29:
- https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/overview
- https://docs.perplexity.ai/api-reference/agent-post
- https://docs.perplexity.ai/docs/agent-api/tools/web-search
- https://docs.perplexity.ai/docs/agent-api/models
"""

from __future__ import annotations

import httpx

from .base import Answer, Citation, Setup, post_json, unfinished

URL = "https://api.perplexity.ai/v1/agent"


def ask(setup: Setup, question: str, answer: Answer, http: httpx.Client) -> None:
    body = {
        "model": setup.engine.model,
        "input": question,
        "tools": [{"type": "web_search"}],
        "tool_choice": "required",  # with "auto" the model may skip the search
        "max_steps": 1,  # one round of searching, then the answer; today's documented default, sent so it can't drift
    }
    data = post_json(http, URL, body, {"Authorization": f"Bearer {setup.engine.api_key}"})
    answer.raw = [data]
    answer.model_returned = str(data.get("model", ""))
    output = data.get("output", [])
    answer.search_performed = any(item.get("type") == "search_results" for item in output)
    texts = []
    for item in output:
        if item.get("type") == "message":
            texts += [part["text"] for part in item.get("content", []) if part.get("text")]
        elif item.get("type") == "search_results":
            # Perplexity's docs name this list, not markers in the text, as the source of truth for citations.
            answer.citations += [Citation(r["url"], r.get("title", "")) for r in item.get("results", []) if r.get("url")]
    answer.text = "\n".join(texts).strip()
    answer.error = unfinished(data)
