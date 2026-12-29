"""Trace a wrong fact back to where it came from.

Fetch the pages the answer cited (then the pages its search returned), and look for the wrong
claim on each one. Label the source: the company's own site, a third party, or no source
(the model's memory, when web search was off).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .context import same_site
from .engines import Answer
from .page import parse_html
from .parity import _plain

STOPWORDS = set("a an and are as at be by for from has have in is it its of on or that the this to was were with".split())


@dataclass
class Trace:
    answer_index: int
    fact_id: str
    wrong_claim: str
    source: str  # "own site", "third party", "no source", "not found on cited pages", "nothing to trace"
    pages: list[str] = field(default_factory=list)  # pages that contain the claim
    checked: list[str] = field(default_factory=list)


def trace(answer_index: int, fact_id: str, wrong_claim: str, answer: Answer, company_url: str, fetcher) -> Trace:
    result = Trace(answer_index, fact_id, wrong_claim, "")
    candidates = [c.url for c in answer.citations] + [c.url for c in answer.sources]
    if not candidates:
        result.source = "no source" if answer.setting == "no-web" else "no cited source"
        return result
    if not wrong_claim.strip():
        result.source = "nothing to trace"
        return result
    for url in candidates[:10]:
        page = fetcher.get(url)
        result.checked.append(url)
        if page.ok and "html" in page.content_type.lower():
            text = parse_html(page.text).visible_text
        else:
            text = page.text if page.ok else ""
        if text and contains_claim(text, wrong_claim):
            result.pages.append(url)
    if not result.pages:
        result.source = "not found on cited pages"
    elif any(same_site(url, company_url) for url in result.pages):
        result.source = "own site"
    else:
        result.source = "third party"
    return result


def contains_claim(page_text: str, claim: str) -> bool:
    """True when the claim appears on the page, word for word or by all its distinctive words."""
    page = _plain(page_text)
    plain = _plain(claim)
    if plain and plain in page:
        return True
    words = [w for w in plain.split() if w not in STOPWORDS and (len(w) > 3 or w.isdigit())]
    if len(words) < 2:
        return False
    page_words = set(page.split())
    return all(w in page_words for w in words)


def own_site_first(traces: list[Trace]) -> list[Trace]:
    order = {"own site": 0, "third party": 1, "not found on cited pages": 2, "no cited source": 3, "no source": 4}
    return sorted(traces, key=lambda t: order.get(t.source, 5))

