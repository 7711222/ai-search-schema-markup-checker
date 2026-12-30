"""Do the labels describe the same company the same way on every page? Compares pages of one run; opens nothing."""

from __future__ import annotations

import html
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .context import Context, site_key
from .model import Finding
from .page import text_values, types_of, url_values, values, walk
from .parity import COMPANY_ENDINGS, COMPANY_WORDS, STREET_WORDS, _national, _tokens

# Two values of one of these can't both be right, unless a page gives both.
FACTS = {"name": "name", "legalName": "legal name", "telephone": "phone number", "email": "email address",
         "foundingDate": "founding year", "streetAddress": "street address"}
# An entry that says how it relates to a bigger company is a branch, not the company itself.
BELONGS_TO = ("parentOrganization", "branchOf")
PARTS = re.compile(r"(?:^|\.)(?:department|subOrganization)\b")
SHOWN = 5  # values and page names in one message


@dataclass
class Entry:
    """What one page's labels say about one company or person."""
    id: str  # the full @id, or ""
    relative: bool  # the @id is only a part such as "#org", so it is another one on every page
    owner: bool  # it stands for the company that owns the site
    facts: dict[str, list[str]]


def entries(ctx: Context) -> list[Entry]:
    out = []
    base = ctx.page.url or ctx.url
    for top in ctx.parsed.nodes:
        for node, path in walk(top):
            if not ctx.is_identity(node):
                continue
            raw = node.get("@id") if isinstance(node.get("@id"), str) else ""
            raw = "" if raw.startswith("_:") else raw  # a label that only means something inside its own block
            person = any(ctx.vocab.is_a(t, "Person") for t in types_of(node))
            # With no url of its own, an @id on the home page ("https://site/#organization") says the same thing.
            home = any(_is_home(urljoin(base, u), ctx.origin) for u in url_values(node) or ([urljoin(base, raw)] if raw else []))
            branch = any(values(node, r) for r in BELONGS_TO) or PARTS.search(path)
            facts = {field: _values(ctx, node, field) for field in FACTS}
            facts = {field: found for field, found in facts.items() if found}
            if facts:
                out.append(Entry(urljoin(base, raw) if raw else "", bool(raw) and not urlsplit(raw).scheme and not raw.startswith("/"),
                                 home and not person and not branch, facts))
    return out


def _is_home(url: str, origin: str) -> bool:
    parts = urlsplit(url)
    return bool(origin) and site_key(url) == site_key(origin) and not parts.path.strip("/") and not parts.query


def _values(ctx: Context, node: dict, field: str) -> list[str]:
    holders = [node]
    if field == "streetAddress":
        holders = [a for a in map(ctx.full, values(node, "address")) if isinstance(a, dict)]
    found = [html.unescape(v).strip() for holder in holders for v in text_values(holder, field)]
    return list(dict.fromkeys(v for v in found if v))


def _key(field: str, value: str) -> str:
    """One spelling for each way of writing the same fact."""
    if field == "telephone":
        return (_national(value) or [_joined(value)])[0]
    if field == "foundingDate":
        year = re.search(r"\d{4}", value)
        return year.group() if year else _joined(value)
    if field == "email":
        return value.casefold().removeprefix("mailto:")
    if field == "streetAddress":
        return _joined(value, STREET_WORDS)
    return _joined(value, COMPANY_WORDS)


def _joined(value: str, words: dict[str, str] | None = None) -> str:
    return " ".join(word for word, _, _ in _tokens(value, words or {})) or value.casefold()


def _without_ending(name: str) -> str:
    words = _joined(name, COMPANY_WORDS).split()
    while len(words) > 1 and words[-1] in COMPANY_ENDINGS:
        words.pop()
    return " ".join(words)


# --- comparing the pages ---

def compare(pages: dict[str, list[Entry]]) -> tuple[list[Finding], str]:
    """`pages` maps each checked page to its entries. Returns the findings, and one line on what was compared."""
    known = {e.id for found in pages.values() for e in found if e.owner and e.id}
    owners = [(page, e) for page, found in pages.items() for e in found if e.owner or e.id in known]
    with_owner = {page for page, _ in owners}
    if len(with_owner) < 2:
        have = f"{len(with_owner)} of {len(pages)}" if pages else "None"
        note = f"The company was not compared. {have} checked pages have an entry for the company that owns this site, and it takes two."
        return _others(pages, set()), note
    note = f"Compared the company entry on {len(with_owner)} of {len(pages)} checked pages."
    if len(with_owner) < len(pages):
        note += f" The others have no entry for the company that owns the site: {_list([p for p in pages if p not in with_owner])}."
    if _separate_places(owners):
        found = [Finding("by hand", "The company entries have different @ids and different street addresses, but all give the home page as their "
                                    "url. If they are branches, give each one its own page as its url, and name the main company in "
                                    "parentOrganization. If they are one company, use one @id and one address.")]
        return found + _others(pages, set()), note
    return _facts(owners, "the company") + _ids(owners) + _others(pages, known), note


def _separate_places(owners: list[tuple[str, Entry]]) -> bool:
    streets = defaultdict(set)
    for _, e in owners:
        if e.id and not e.relative:
            streets[e.id] |= {_key("streetAddress", s) for s in e.facts.get("streetAddress", [])}
    known = [s for s in streets.values() if s]
    return len(known) > 1 and sum(map(len, known)) == len(set().union(*known))  # no two share a street


def _others(pages: dict[str, list[Entry]], done: set[str]) -> list[Finding]:
    """Every other company or person: one @id stands for one of them, so its facts must agree too."""
    groups = defaultdict(list)
    for page, found in pages.items():
        for e in found:
            if e.id and e.id not in done:
                groups[e.id].append((page, e))
    return [f for key, group in groups.items() for f in _facts(group, _short(key))]


def _ids(owners: list[tuple[str, Entry]]) -> list[Finding]:
    relative = sorted({page for page, e in owners if e.relative})
    out = []
    if len(relative) > 1:
        out.append(Finding("warning", f"The company's @id is only a part of an address on {len(relative)} pages ({_list(relative)}). Machines add the "
                                      "page's own address to it, so it is a different @id on every page. Write the full address."))
    ids = defaultdict(set)
    for page, e in owners:
        if e.id and not e.relative:
            ids[e.id].add(page)
    if _differs(ids):
        out.append(Finding("warning", f"The company has {len(ids)} different @ids, so it reads as {len(ids)} companies: {_versions(ids)}. "
                                      "Pick one and use it on every page."))
    return out


def _facts(group: list[tuple[str, Entry]], who: str) -> list[Finding]:
    out = []
    for field, plain in FACTS.items():
        sets = _versions_of(field, group)
        if not _differs(sets):
            continue
        ending_only = field in ("name", "legalName") and len({_without_ending(v) for v in sets}) == 1
        extra = " Only the company ending differs." if ending_only else ""
        out.append(Finding("warning" if ending_only else "error",
                           f"The pages disagree on the {plain} of {who}: {_versions(sets)}.{extra}"))
    return out


def _differs(versions: dict[str, set[str]]) -> bool:
    """True when some page says something else. Two versions on every page alike is that page's own problem, reported there."""
    return len(versions) > 1 and len({frozenset(pages) for pages in versions.values()}) > 1


def _versions_of(field: str, group: list[tuple[str, Entry]]) -> dict[str, set[str]]:
    """{value: pages} for each version that no page ties to another. A page that gives two phone numbers says both are right."""
    parent: dict[str, str] = {}

    def root(key: str) -> str:
        while parent[key] != key:
            key = parent[key]
        return key

    shown, seen = defaultdict(Counter), defaultdict(set)
    for page, e in group:
        keys = []
        for value in e.facts.get(field, []):
            key = _key(field, value)
            parent.setdefault(key, key)
            shown[key][value] += 1
            seen[key].add(page)
            keys.append(key)
        for key in keys[1:]:
            parent[root(key)] = root(keys[0])
    joined, spelled = defaultdict(set), defaultdict(Counter)
    for key in parent:
        joined[root(key)] |= seen[key]
        spelled[root(key)] += shown[key]
    return {spelled[r].most_common(1)[0][0]: found for r, found in joined.items()}


def _versions(found: dict[str, set[str]]) -> str:
    """The most common version first, so the odd one out is easy to see."""
    ranked = sorted(found.items(), key=lambda i: (-len(i[1]), i[0]))
    parts = [f'"{_short(value)}" on {_list(sorted(pages))}' for value, pages in ranked[:SHOWN]]
    return "; ".join(parts) + (f"; and {len(ranked) - SHOWN} more" if len(ranked) > SHOWN else "")


def _list(pages: list[str]) -> str:
    if len(pages) <= SHOWN:
        return ", ".join(pages)
    return f"{len(pages)} pages, such as {', '.join(pages[:2])}"


def _short(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= 90 else text[:87] + "..."
