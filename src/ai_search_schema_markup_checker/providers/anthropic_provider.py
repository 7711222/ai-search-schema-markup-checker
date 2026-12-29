"""Anthropic, through the Messages API and the official SDK.

Docs, checked 2026-12-29:
- https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool
- https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions
- https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/server-side-fallback
"""

from __future__ import annotations

from .base import Answer, Citation, Setup

# There is no setting here that forces a search, so Claude can decide not to. `search_performed` records it.
WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 5}


def ask(setup: Setup, question: str, answer: Answer, client) -> None:
    if client is None:
        client = anthropic_client(setup.engine.api_key)
    tools = [WEB_SEARCH] if setup.web else []
    messages: list = [{"role": "user", "content": question}]
    extra: dict = {}
    response = None
    answer.raw = []
    # If the model declines, the API re-runs the request on a fallback model.
    # The model that actually answered is recorded from response.model.
    fallback = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if setup.fallback else {}
    blocks: list = []  # a paused turn is one answer spread over several responses
    for _ in range(6):  # the first call plus at most five resumes of a paused search turn
        response = client.beta.messages.create(
            model=setup.engine.model,
            max_tokens=16000,
            messages=messages,
            output_config={"effort": "medium"},
            **fallback,
            **({"tools": tools} if tools else {}),
            **extra,
        )
        answer.raw.append(response.model_dump(mode="json", warnings=False))
        blocks += response.content
        container = getattr(response, "container", None)
        if container is not None and getattr(container, "id", None):
            extra["container"] = container.id
        if response.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": response.content})
    answer.model_returned = str(response.model)
    # A failed search comes back as one error object instead of a list.
    searches = [b for b in blocks if b.type == "web_search_tool_result" and isinstance(b.content, list)]
    if setup.web:
        answer.search_performed = bool(searches)
    if response.stop_reason == "refusal":
        answer.error = "The model declined to answer."
        return
    if response.stop_reason in ("max_tokens", "pause_turn"):
        answer.error = f"The answer was cut off ({response.stop_reason})."
    for block in searches:
        # Kept so a wrong claim can be traced even when the model didn't attach a citation to that sentence.
        answer.sources += [Citation(r.url, getattr(r, "title", "") or "") for r in block.content if getattr(r, "url", None)]
    texts = []
    for block in blocks:
        if block.type == "text":
            texts.append(block.text)
            for cite in getattr(block, "citations", None) or []:
                url = getattr(cite, "url", None)
                if url:
                    answer.citations.append(Citation(url, getattr(cite, "title", "") or ""))
    answer.text = "".join(texts).strip()


def anthropic_client(api_key: str = "", http_client=None):
    """Anthropic's official SDK. `http_client` (an httpx2.Client) is only for tests."""
    import anthropic

    kwargs: dict = {"max_retries": 4}
    if api_key:
        kwargs["api_key"] = api_key
    if http_client is not None:
        kwargs["http_client"] = http_client
    return anthropic.Anthropic(**kwargs)  # with no key, the SDK finds `ant auth login` itself
