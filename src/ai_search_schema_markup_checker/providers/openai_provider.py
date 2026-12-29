"""OpenAI, through the Responses API.

Docs, checked 2026-12-29:
- https://developers.openai.com/api/docs/guides/tools-web-search
- https://developers.openai.com/api/docs/models/gpt-5.5
- https://developers.openai.com/api/docs/models/gpt-6.3-astra
"""

from __future__ import annotations

import httpx

from .base import Answer, Citation, Setup, post_json, unfinished

URL = "https://api.openai.com/v1/responses"


def ask(setup: Setup, question: str, answer: Answer, http: httpx.Client) -> None:
    body: dict = {"model": setup.engine.model, "input": question}
    if setup.web:
        body["tools"] = [{"type": "web_search"}]
        body["tool_choice"] = "required"  # with "auto" the model may skip the search
    data = post_json(http, URL, body, {"Authorization": f"Bearer {setup.engine.api_key}"})
    answer.raw = [data]
    answer.model_returned = str(data.get("model", ""))
    output = data.get("output", [])
    if setup.web:
        answer.search_performed = any(i.get("type") == "web_search_call" and i.get("status") == "completed" for i in output)
    texts = []
    for item in output:
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("text"):
                texts.append(part["text"])
            for note in part.get("annotations", []) or []:
                if note.get("type") == "url_citation" and note.get("url"):
                    answer.citations.append(Citation(note["url"], note.get("title", "")))
    answer.text = "\n".join(texts).strip()
    answer.error = unfinished(data)
