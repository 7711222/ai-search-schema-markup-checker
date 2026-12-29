"""Level 2, Identified: can machines tell this company apart from every other one?"""

from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit

from .context import Context, same_site
from .model import Check
from .page import text_values, url_values, values
from .parity import PageText

WIKIDATA_API = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
GLEIF_API = "https://api.gleif.org/api/v1/lei-records/{lei}"
GONE = (404, 410)
MAX_LINKS = 20  # opened on one page, so a hostile page can't aim this tool at someone else's site
MAX_RECORDS = 5  # of each kind
FAR_DOWN = 300  # words. This tool's own cut-off for "near the top"; no source sets one
NOT_THEM = re.compile(
    r"\b(?:not to be confused with|not (?:affiliated|associated|connected|related) (?:with|to)|no (?:relation|connection) to|"
    r"unrelated to)\b", re.I)
RECORD_SITE = re.compile(r"(?:^|\.)(?:gov|gov\.[a-z]{2}|gc\.ca|gouv\.fr|gleif\.org|wikidata\.org|opencorporates\.com)$")


def run(ctx: Context) -> list[Check]:
    node = ctx.main_identity()
    if node is None:
        return []
    return [same_as(ctx, node), identifiers(ctx, node), disambiguation(ctx, node)]


def same_as(ctx: Context, node: dict) -> Check:
    check = Check(
        "same-as", 2, "sameAs links point to the company's other profiles, and they work",
        "sameAs ties the site to the company's profiles elsewhere, so machines know they are one "
        "company. A dead link ties it to nothing.",
        ["https://schema.org/sameAs", "https://developers.google.com/search/docs/appearance/structured-data/organization"],
        fix="List the company's real profiles in sameAs, such as LinkedIn or an official registry page, and remove dead ones.",
    )
    links = url_values(node, "sameAs")
    if not links:
        links = _own_name_links(ctx, node)
        if links:
            check.by_hand("The profile links are on the person, not on the company of the same name. That's right for a person who works "
                          "under their own name. If the company has profiles of its own, add them to the company too.")
    if not links:
        check.error("The company node has no sameAs links.")
        return check
    opened = 0
    for link in dict.fromkeys(links):
        if not link.startswith(("http://", "https://")):
            check.error(f'sameAs "{link}" isn\'t a full URL.')
            continue
        if same_site(link, ctx.origin):
            check.warning(f"sameAs {link} points back to this site. sameAs is for profiles elsewhere.")
            continue
        if not ctx.lookups:
            continue
        opened += 1
        if opened > MAX_LINKS:
            continue
        page = ctx.fetcher.get(link)
        if page.status in GONE:
            check.error(f"sameAs {link} is gone (HTTP {page.status}).")
        elif page.error:
            check.info(f"Couldn't confirm sameAs {link} ({page.error}).")
        elif not page.ok:
            check.info(f"Couldn't confirm sameAs {link} (HTTP {page.status}; many sites block automated checks).")
    if opened > MAX_LINKS:
        check.by_hand(f"Only the first {MAX_LINKS} links were opened. Open the other {opened - MAX_LINKS} yourself.")
    if not ctx.lookups:
        check.not_checked = "whether these links open."
    check.summary = f"{len(set(links))} sameAs link{'' if len(set(links)) == 1 else 's'}."
    return check


def _own_name_links(ctx: Context, company: dict) -> list[str]:
    """Hard case 2, a person and their company: sameAs belongs on the Person, joined by founder or worksFor."""
    names = {_norm(n) for n in text_values(company, "name")}
    links = []
    for person in ctx.identity_nodes():
        joined = any(ctx.full(v) is person for v in values(company, "founder")) or any(ctx.full(v) is company for v in values(person, "worksFor"))
        if joined and names & {_norm(n) for n in text_values(person, "name")}:
            links += url_values(person, "sameAs")
    return links


def identifiers(ctx: Context, node: dict) -> Check:
    check = Check(
        "identifiers", 2, "Public identifiers are valid and match the company",
        "A Wikidata item or a Legal Entity Identifier (LEI) is a public record that names exactly one "
        "company. A wrong one ties the site to someone else.",
        ["https://www.wikidata.org/wiki/Wikidata:Notability", "https://www.gleif.org/en/about-lei/introducing-the-legal-entity-identifier-lei",
         "https://www.iso.org/standard/78829.html"],
        fix="Correct or remove the ID. If the company is in an official registry, link to its own record there.",
    )
    names = {_norm(n) for n in text_values(node, "name") + text_values(node, "legalName") + text_values(node, "alternateName")}
    found = 0
    for qid in _wikidata_ids(url_values(node, "sameAs"))[:MAX_RECORDS]:
        found += 1
        if not ctx.lookups:
            continue
        page = ctx.fetcher.get(WIKIDATA_API.format(qid=qid))
        if page.status in GONE:
            check.error(f"Wikidata item {qid} doesn't exist.")
            continue
        labels = _wikidata_labels(page.text, qid)
        if labels is None:
            check.info(f"Couldn't read Wikidata item {qid}.")
        elif names and not names & {_norm(label) for label in labels}:
            check.error(f"Wikidata item {qid} is named {', '.join(sorted(labels)[:3])}, not the company on this site.")
    for lei in [v.strip().upper() for v in text_values(node, "leiCode")][:MAX_RECORDS]:
        found += 1
        if not lei_checksum_ok(lei):
            check.error(f'The LEI "{lei}" isn\'t valid (wrong length or check digits).')
            continue
        if not ctx.lookups:
            continue
        page = ctx.fetcher.get(GLEIF_API.format(lei=quote(lei)))
        if page.status in GONE:
            check.error(f"The LEI {lei} isn't in the GLEIF register.")
            continue
        legal = _gleif_name(page.text)
        if legal is None:
            check.info(f"Couldn't read the GLEIF record for {lei}.")
        elif names and _norm(legal) not in names:
            check.warning(f'The GLEIF record for {lei} names "{legal}". Put that legal name in legalName.')
    if found and not ctx.lookups:
        check.not_checked = "whether these public records name this company."
    records = _record_links(ctx, node)
    check.summary = f"{found} public ID{'' if found == 1 else 's'} (Wikidata or LEI). " + (
        "Links to government or public record sites: " + ", ".join(records[:3]) + ". Make sure each opens this company's own record."
        if records else "No links to an official registry found.")
    if not found:
        check.info("No Wikidata item or LEI on the company node. Not every company qualifies for either.")
    return check


def disambiguation(ctx: Context, node: dict) -> Check:
    check = Check(
        "disambiguation", 2, 'The company says who it is "not to be confused with"',
        "When another business has a similar name, AI tools mix the two up. A short sentence that "
        "names the difference, on the page and in disambiguatingDescription, keeps them apart.",
        ["https://schema.org/disambiguatingDescription"],
        fix="If another business has a similar name, write one sentence such as \"Not to be confused with ...\" near the top of the page "
            "and repeat it in the labels. If none does, you can ignore this.",
    )
    page = PageText(ctx.parsed.shown_text)
    sentence = _not_them_sentence(page.raw)
    texts = text_values(node, "disambiguatingDescription")
    if not texts:
        check.warning(
            "No disambiguatingDescription. If another business has a similar name, add one sentence "
            "saying how this company differs, and show it on the page too."
            + (f' The page already says "{sentence}" Copy that into the labels.' if sentence else "")
        )
        return check
    for text in texts:
        if page.contains(text):
            before, total = page.words_before(text), len(page.raw.split())
            check.summary = f"The sentence is on the page, after {before} of {total} words."
            if before > FAR_DOWN:
                check.by_hand(f"The sentence is on the page, but only after {before} words. Move it nearer the top if people mix the two up.")
        elif sentence:
            check.by_hand(f'The labels say "{text}", and the page says "{sentence}" Make sure both say the same thing.')
        else:
            check.warning("The disambiguatingDescription isn't on the visible page, so AI tools reading the text won't see it.")
    return check


def _not_them_sentence(text: str) -> str:
    said = NOT_THEM.search(text)
    if not said:
        return ""
    before = re.split(r"[.!?]\s", text[max(0, said.start() - 200):said.start()])[-1]
    after = re.split(r"(?<=[.!?])(?:\s|$)", text[said.start():said.end() + 200])[0]
    return (before + after).strip()


def _record_links(ctx: Context, node: dict) -> list[str]:
    links = url_values(node, "sameAs") + [u for u in text_values(node, "identifier") if "://" in u] + ctx.parsed.links
    return [u for u in dict.fromkeys(links) if RECORD_SITE.search(urlsplit(u).netloc.lower())]


def lei_checksum_ok(lei: str) -> bool:
    """ISO 17442: 20 characters, the last two are check digits (ISO 7064 MOD 97-10)."""
    if not re.fullmatch(r"[0-9A-Z]{18}[0-9]{2}", lei):
        return False
    digits = "".join(str(int(ch, 36)) for ch in lei)
    return int(digits) % 97 == 1


def _wikidata_ids(links: list[str]) -> list[str]:
    out = []
    for link in links:
        parts = urlsplit(link)
        if parts.netloc.endswith("wikidata.org"):
            match = re.search(r"/(?:wiki|entity)/(Q\d+)$", parts.path)
            if match:
                out.append(match.group(1))
    return list(dict.fromkeys(out))


def _wikidata_labels(text: str, qid: str) -> set[str] | None:
    try:
        entity = next(iter(json.loads(text)["entities"].values()))
    except (ValueError, KeyError, StopIteration, TypeError):
        return None
    labels = {v["value"] for v in entity.get("labels", {}).values()}
    labels |= {a["value"] for values in entity.get("aliases", {}).values() for a in values}
    return labels


def _gleif_name(text: str) -> str | None:
    try:
        return json.loads(text)["data"]["attributes"]["entity"]["legalName"]["name"]
    except (ValueError, KeyError, TypeError):
        return None


def _norm(value: str) -> str:
    value = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|plc|gmbh)\b\.?", "", value.casefold())
    return "".join(ch for ch in value if ch.isalnum())
