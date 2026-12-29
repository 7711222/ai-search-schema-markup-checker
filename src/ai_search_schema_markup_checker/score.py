"""Score answers by matching text and links, by PREREGISTRATION.md section 3 and the readings in README.md. No AI judge.

A prompts.yaml file has no field for the business name. On `kind: unnamed` prompts, the expected facts are
the business name and the expected sources are its own site, so a mention is any of those in the answer.
"""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

from .config import Prompt
from .matching import same_marks
from .providers.base import Answer

NO_DATA = "no data"
SCORING_RULES = 1  # raise this when matching changes, so `proof compare` never mixes answers scored in two ways
CITATION_RULES = {
    "openai": "pages the answer cites",
    "anthropic": "pages the answer cites",
    "perplexity": "every page the search returned",
}
CITATION_NOTE = ("Citation rates can't be compared between engines. Perplexity counts every page its search returned; "
                 "OpenAI and Anthropic count only pages the answer cites.")


def score(prompt: Prompt, answer: Answer) -> dict:
    if answer.error or not answer.text.strip():
        return {"status": NO_DATA, "search_ran": None, "expected_citation": None, "expected_fact": None,
                "facts": [], "mention": None}
    text = same_marks(answer.text)  # for matching only; the saved answer keeps its own characters
    facts = [{"fact": fact, "found": same_marks(fact) in text} for fact in prompt.expected_facts]
    mention = None
    if prompt.kind == "unnamed":
        domains = {_split(source)[0] for source in prompt.expected_sources} - {""}
        mention = any(f["found"] for f in facts) or any(same_marks(domain) in text for domain in domains)
    return {
        "status": "ok",
        "search_ran": bool(answer.search_performed),
        "expected_citation": any(cites(c.url, source) for c in answer.citations for source in prompt.expected_sources),
        "expected_fact": all(f["found"] for f in facts),
        "facts": facts,
        "mention": mention,
    }


def cites(url: str, expected: str) -> bool:
    """A bare domain matches any page on it or its subdomains. A full address matches only that page."""
    host, path, query = _split(url)
    want_host, want_path, want_query = _split(expected)
    if not host or not want_host:
        return False
    if not want_path and not want_query:
        return host == want_host or host.endswith("." + want_host)
    # Trackers such as ?utm_source=openai don't make it a different page.
    return (host, path) == (want_host, want_path) and (not want_query or query == want_query)


def _split(url: str) -> tuple[str, str, str]:
    try:
        parts = urlsplit(url.strip() if "://" in url else "https://" + url.strip())
        return (parts.hostname or "").removeprefix("www."), unquote(parts.path).rstrip("/"), parts.query
    except ValueError:
        return "", "", ""


def summarize(rows: list[dict], providers: list[str], planned_each: int) -> dict:
    """Counts per engine. Failed calls are left out of every "x of n", and answers with no search are kept apart."""
    out = {}
    for provider in providers:
        mine = [r for r in rows if r["provider"] == provider]
        valid = [r for r in mine if r["scores"]["status"] == "ok"]
        searched = [r for r in valid if r["scores"]["search_ran"]]
        unsearched = [r for r in valid if not r["scores"]["search_ran"]]
        out[provider] = {
            "status": "ok" if valid else NO_DATA,
            "planned_calls": planned_each,
            "answers": len(valid),
            "no_data_calls": len(mine) - len(valid),
            "citation_rule": CITATION_RULES[provider],
            "search_ran": _group(searched),
            "no_search_ran": _group(unsearched),
        }
    return out


def _group(rows: list[dict]) -> dict:
    return {"answers": len(rows), **{role: {measure: _count(rows, role, measure)
                                            for measure in ("expected_citation", "expected_fact", "mention")}
                                     for role in ("test", "control")}}


def _count(rows: list[dict], role: str, measure: str) -> dict | str:
    values = [r["scores"][measure] for r in rows if r["prompt_role"] == role and r["scores"][measure] is not None]
    return {"yes": sum(values), "of": len(values)} if values else NO_DATA


def summary_text(summary: dict) -> str:
    lines = ["Counts are x of n. Failed calls are left out of n."]
    for provider, s in summary.items():
        lines.append("")
        if s["status"] == NO_DATA:
            lines.append(f"{provider}: no data ({s['no_data_calls']} failed or empty calls, {s['planned_calls']} planned)")
            continue
        lines.append(f"{provider}: {s['answers']} answers, {s['no_data_calls']} calls with no data")
        lines += _group_text("Search ran", s["search_ran"])
        if s["no_search_ran"]["answers"]:
            lines += _group_text("No search ran, so these come from the model's memory", s["no_search_ran"])
        lines.append(f"  Citations count {s['citation_rule']}.")
    return "\n".join([*lines, "", CITATION_NOTE])


def _group_text(title: str, group: dict) -> list[str]:
    if not group["answers"]:
        return [f"  {title}: no data"]
    lines = [f"  {title}: {group['answers']} answers"]
    for role in ("test", "control"):
        counts = [f"{name} {c['yes']} of {c['of']}" for name, c in (
            ("expected citation", group[role]["expected_citation"]), ("expected fact", group[role]["expected_fact"]),
            ("mention", group[role]["mention"])) if c != NO_DATA]
        lines.append(f"    {role} prompts: {', '.join(counts) or NO_DATA}")
    return lines
