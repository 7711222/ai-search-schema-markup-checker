"""What every provider shares: the answer record, and one careful way to send a request."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import httpx

from ..settings import Engine

TIMEOUT = 120.0
RETRY_STATUS = {429, 500, 502, 503, 504, 529}
UNFINISHED = {"failed", "incomplete", "cancelled"}


@dataclass
class Citation:
    url: str
    title: str = ""


@dataclass
class Answer:
    engine: str
    setting: str          # "web" or "no-web"
    model_requested: str
    model_returned: str   # what the API says it used; this is the version that matters
    question_id: str
    question: str
    repeat: int
    text: str = ""
    citations: list[Citation] = field(default_factory=list)  # sources the answer cited
    sources: list[Citation] = field(default_factory=list)    # pages the search returned but the answer didn't cite
    asked_at: str = ""
    error: str = ""
    search_performed: bool | None = None  # what the API reported; None when the call failed or an old run didn't record it

    # The API's replies as they came back. Not a dataclass field, so older run files keep their format.
    raw = None

    @property
    def config(self) -> str:
        return f"{self.engine} ({self.setting})"


@dataclass
class Setup:
    """One engine at one web-search setting."""
    engine: Engine
    web: bool
    fallback: bool = True  # let Anthropic answer with another model when Claude declines; off for `--config` runs

    @property
    def setting(self) -> str:
        return "web" if self.web else "no-web"

    @property
    def label(self) -> str:
        return f"{self.engine.name} ({self.setting})"


def post_json(http: httpx.Client, url: str, body: dict, headers: dict, attempts: int = 5) -> dict:
    """POST with polite retries: waits on 429 and server errors, honoring Retry-After."""
    for attempt in range(attempts):
        response = http.post(url, json=body, headers={"Content-Type": "application/json", **headers})
        if response.status_code in RETRY_STATUS and attempt < attempts - 1:
            time.sleep(_retry_after(response, attempt))
            continue
        if response.status_code >= 400:
            # Not shortened here: cutting the text first could leave half a key that remove_key can't match.
            raise RuntimeError(f"HTTP {response.status_code}: {response.text}")
        return response.json()
    raise RuntimeError("gave up after retries")


def _retry_after(response: httpx.Response, attempt: int) -> float:
    try:
        return min(60.0, float(response.headers.get("retry-after", "")))
    except ValueError:
        return min(60.0, 2.0 * (2 ** attempt))


def unfinished(data: dict) -> str:
    """OpenAI and Perplexity can return HTTP 200 for an answer that failed or was cut off."""
    if data.get("status") not in UNFINISHED:
        return ""
    detail = (data.get("error") or {}).get("message") or (data.get("incomplete_details") or {}).get("reason") or "no reason given"
    return f"The API returned status {data['status']}: {detail}"


def remove_key(message: str, key: str) -> str:
    if key:
        message = message.replace(key, "[key removed]")
    # Some error messages quote part of the key, such as sk-abcd****wxyz.
    return re.sub(r"\b(sk|pplx)-[\w*.-]{8,}", "[key removed]", message)[:500]


def dedupe(citations: list[Citation]) -> list[Citation]:
    seen: dict[str, Citation] = {}
    for c in citations:
        seen.setdefault(c.url, c)
    return list(seen.values())
