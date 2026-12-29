"""Turn a fact file into one snippet: JSON-LD, the same facts in visible words, and a credit line.

The visible paragraph carries every fact the JSON-LD carries, because AI tools read the
visible text and skip schema-only facts (see parity.py for the sources).
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import yaml

from .facts import FOUNDER, Address, Facts, Location, Offering, PlanEntity, PlanFacts, load_plan
from .safety import SafeLoader

# Where the credit line points. The repo isn't public yet, so this is John Strozier's profile;
# change it to the repo address once that page exists.
REPO_URL = "https://github.com/JohnStroz"
WIKIDATA = "https://www.wikidata.org/wiki/"


def graph(facts: Facts) -> dict:
    org: dict = {
        "@type": facts.type,
        "@id": facts.id,
        "name": facts.name,
        "url": facts.url,
        "description": facts.description,
    }
    if facts.legal_name:
        org["legalName"] = facts.legal_name
    if facts.alternate_names:
        org["alternateName"] = _one_or_many(facts.alternate_names)
    if facts.concepts:
        org["additionalType"] = _one_or_many([WIKIDATA + q for q in facts.concepts])
    if facts.not_to_be_confused_with:
        org["disambiguatingDescription"] = disambiguation(facts)
    if facts.founded:
        org["foundingDate"] = facts.founded
    if facts.logo:
        org["logo"] = facts.logo
    if facts.telephone:
        org["telephone"] = facts.telephone
    if facts.email:
        org["email"] = facts.email
    if facts.address:
        org["address"] = _address(facts.address)
    same_as = list(facts.profiles) + ([WIKIDATA + facts.wikidata] if facts.wikidata else [])
    if same_as:
        org["sameAs"] = _one_or_many(same_as)
    if facts.lei:
        org["leiCode"] = facts.lei
    if facts.parent:
        parent = {"@type": "Organization", "name": str(facts.parent["name"])}
        if facts.parent.get("url"):
            parent["url"] = str(facts.parent["url"])
        org["parentOrganization"] = parent
    if facts.offerings:
        org["hasOfferCatalog"] = _catalog(facts, facts.offerings, f"{facts.name} offerings", "offerings")

    nodes = [org]
    for location in facts.locations:
        nodes.append(_location(facts, location))
    return {"@context": "https://schema.org", "@graph": nodes}


def disambiguation(facts: Facts) -> str:
    parts = [f"{c.name}: {c.difference.rstrip('.')}" for c in facts.not_to_be_confused_with]
    return f"{facts.name} is not to be confused with " + "; ".join(parts) + "."


def paragraph(facts: Facts) -> str:
    """The same facts in plain, visible words."""
    e = html.escape
    out = ['<div class="proof-facts">']
    out.append(f"  <p>{e(_sentence(facts.description))}</p>")
    details = []
    if facts.legal_name and facts.legal_name != facts.name:
        details.append(f"Legal name: {e(_sentence(facts.legal_name))}")
    if facts.alternate_names:
        details.append(f"Also known as {e(_sentence(_join(facts.alternate_names)))}")
    if facts.founded:
        details.append(f"Founded in {e(facts.founded)}.")
    if facts.parent:
        details.append(f"Part of {e(_sentence(str(facts.parent['name'])))}")
    if details:
        out.append("  <p>" + " ".join(details) + "</p>")
    contact = _contact(facts.address, facts.telephone, facts.email)
    if contact:
        out.append(f"  <p>{contact}</p>")
    if facts.locations:
        out.append("  <p>Locations:</p>")
        out.append("  <ul>")
        for location in facts.locations:
            line = e(location.name)
            more = _contact(location.address, location.telephone, location.email)
            out.append(f"    <li>{line}{'. ' + more if more else ''}</li>")
        out.append("  </ul>")
    if facts.offerings:
        out.append("  <p>What we offer:</p>")
        out.append(_offer_list(facts.offerings, "  "))
    if facts.claims:
        out.append("  <ul>")
        out += [f"    <li>{e(_sentence(claim))}</li>" for claim in facts.claims]
        out.append("  </ul>")
    if facts.not_to_be_confused_with:
        out.append(f"  <p>{e(disambiguation(facts))}</p>")
    out.append("</div>")
    return "\n".join(out)


def credit() -> str:
    return (
        '<p class="proof-credit">Company facts published with AI Search Schema Markup Checker by '
        f'<a href="{REPO_URL}" rel="nofollow">John Strozier</a>.</p>'
    )


def jsonld_script(facts: Facts) -> str:
    body = json.dumps(graph(facts), indent=2, ensure_ascii=False)
    body = body.replace("</", "<\\/")  # a value containing </script> can't end the block early
    return f'<script type="application/ld+json">\n{body}\n</script>'


def snippet(facts: Facts, with_credit: bool = True) -> str:
    parts = [
        "<!-- AI Search Schema Markup Checker: keep the JSON-LD and the visible facts together and in step. -->",
        jsonld_script(facts),
        paragraph(facts),
    ]
    if with_credit:
        parts.append(credit())
    return "\n".join(parts) + "\n"


def _location(facts: Facts, location: Location) -> dict:
    node: dict = {
        "@type": location.type,
        "@id": f"{facts.url.rstrip('/')}/#location-{_slug(location.name)}",
        "name": location.name,
        "parentOrganization": {"@id": facts.id},
    }
    if location.url:
        node["url"] = location.url
    if location.telephone:
        node["telephone"] = location.telephone
    if location.email:
        node["email"] = location.email
    if location.address:
        node["address"] = _address(location.address)
    return node


def _catalog(facts: Facts, offerings: list[Offering], name: str, path: str) -> dict:
    return {
        "@type": "OfferCatalog",
        "name": name,
        "itemListElement": [
            {"@type": "Offer", "itemOffered": _service(facts, o, f"{path}-{_slug(o.name)}")} for o in offerings
        ],
    }


def _service(facts: Facts, offering: Offering, path: str) -> dict:
    node: dict = {
        "@type": "Service",
        "@id": f"{facts.url.rstrip('/')}/#{path}",
        "name": offering.name,
        "provider": {"@id": facts.id},
    }
    if offering.description:
        node["description"] = offering.description
    if offering.concept:
        node["additionalType"] = WIKIDATA + offering.concept
    if offering.includes:
        node["hasOfferCatalog"] = _catalog(facts, offering.includes, offering.name, path)
    return node


def _offer_list(offerings: list[Offering], indent: str) -> str:
    e = html.escape
    lines = [f"{indent}<ul>"]
    for o in offerings:
        line = f"{indent}  <li>{e(o.name)}"
        if o.description:
            line += f": {e(_sentence(o.description))}"
        if o.includes:
            line += "\n" + _offer_list(o.includes, indent + "    ") + f"\n{indent}  "
        lines.append(line + "</li>")
    lines.append(f"{indent}</ul>")
    return "\n".join(lines)


def _address(address: Address) -> dict:
    node = {"@type": "PostalAddress"}
    for key, prop in (("street", "streetAddress"), ("city", "addressLocality"), ("region", "addressRegion"),
                      ("postal_code", "postalCode"), ("country", "addressCountry")):
        if getattr(address, key):
            node[prop] = getattr(address, key)
    return node


def _contact(address: Address | None, telephone: str, email: str) -> str:
    e = html.escape
    parts = []
    if address and address.lines():
        parts.append(f"Address: {e(address.lines())}.")
    if telephone:
        parts.append(f"Phone: {e(telephone)}.")
    if email:
        parts.append(f'Email: <a href="mailto:{e(email)}">{e(email)}</a>.')
    return " ".join(parts)


def _one_or_many(values: list):
    return values[0] if len(values) == 1 else values


def _join(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else text + "."


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-") or "item"


class PageError(Exception):
    """The page can't be built. The message is written for the person who asked."""


def write_page(facts_path: str, page: str, out: str, plan: str | None = None, case: str | None = None) -> str:
    """Write one page's files. Returns the parity line. Never overwrites an earlier build."""
    folder = Path(out)
    if (folder / "snippet.jsonld").exists():
        raise PageError(f"{folder} already holds a build. Earlier builds are never overwritten. Choose another folder.")
    facts = load_plan(facts_path)
    entity = _entity_on(facts, page)
    if entity is None:
        raise PageError(f"No entity in the fact file has the home URL {page}.")
    org = facts.of("organization")[0]
    graph, rows, left = page_graph(facts, entity, org)
    visible = page_text(entity, org, rows)
    if graph:
        line, table = _compare(graph, rows, visible, left)
    else:
        line, table = f"Nothing to publish: {left[0]}. Left out as unsure: {len(left)}.", []
    if plan and graph:
        graph.append(_breadcrumbs(plan, page, facts))
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"@context": "https://schema.org", "@graph": graph}, indent=2, ensure_ascii=False) + "\n"
    (folder / "snippet.jsonld").write_text(text, encoding="utf-8")
    script = text.replace("</", "<\\/")  # a value containing </script> can't end the block early
    (folder / "snippet.html").write_text(f'<script type="application/ld+json">\n{script}</script>\n', encoding="utf-8")
    (folder / "visible.md").write_text(visible, encoding="utf-8")
    (folder / "parity.md").write_text(_parity(table, left, line), encoding="utf-8")
    return line


def _compare(graph: list[dict], rows: list[tuple[str, str]], visible: str, left: list[str]):
    """Look for every fact in the markup and in the visible text. A page where they differ is not written."""
    marked = texts(graph)
    table = [(label, value, any(whole(value, text) for text in marked), whole(value, visible)) for label, value in rows]
    problems = [f'"{value}" is missing from the {"visible text" if in_markup else "markup"}.'
                for _, value, in_markup, in_text in table if not (in_markup and in_text)]
    problems += [f'"{text}" is missing from the visible text.' for text in marked if not whole(text, visible)]
    if problems:
        raise PageError("The page was not written, because the markup and the visible text differ:\n  - "
                        + "\n  - ".join(dict.fromkeys(problems)))
    return (f"Parity OK: {sum(row[2] for row in table)} facts in the markup, {sum(row[3] for row in table)} in the "
            f"visible text. Left out as unsure: {len(left)}."), table


def whole(text: str, visible: str) -> bool:
    """The fact appears, and not only as part of a longer word. Line breaks count as spaces."""
    text, visible = " ".join(text.split()), " ".join(visible.split())
    return bool(text) and re.search(rf"(?<![^\W_]){re.escape(text)}(?![^\W_])", visible) is not None


def texts(value) -> list[str]:
    """The facts in some markup that a visitor should be able to read: no addresses, @ids or breadcrumbs."""
    if isinstance(value, dict):
        if value.get("@type") == "BreadcrumbList":
            return []
        return [t for key, item in value.items() if not key.startswith("@") for t in texts(item)]
    if isinstance(value, list):
        return [t for item in value for t in texts(item)]
    if value is None or isinstance(value, bool):
        return []
    return [] if str(value).startswith(("http://", "https://", "#")) or not str(value).strip() else [str(value)]


def _entity_on(facts: PlanFacts, page: str) -> PlanEntity | None:
    want = page if page.startswith("/") else "/" + page
    for entity in facts.entities:
        home = entity.home_url if entity.home_url.startswith("/") else "/" + entity.home_url
        if home.rstrip("/") == want.rstrip("/") or (home in ("/", "") and want in ("/", "")):
            return entity
    return None


SCHEMA_TYPE = {"location": "LocalBusiness", "person": "Person", "service": "Service", "product": "Product",
               "article": "Article"}


def page_graph(facts: PlanFacts, entity: PlanEntity, org: PlanEntity):
    """One page's markup nodes, its facts as (label, value) rows, and what was left out as unsure."""
    if not entity.publishable:
        return [], [], [f"{entity.name} is marked unsure"]
    left = list(entity.unsure)
    if entity.kind == "organization":
        return _organization(facts, org, left)
    rows = [(f"{entity.kind.capitalize()} name", entity.name)]
    node = {"@type": SCHEMA_TYPE[entity.kind], "@id": entity.id,
            "headline" if entity.kind == "article" else "name": entity.name}
    if entity.shown("home_url"):
        node["url"] = _abs(facts, entity.home_url)
    company = {"@type": "Organization", "@id": org.id, "name": org.name}
    if "home_url" not in org.unsure:
        company["url"] = _abs(facts, org.home_url or "/")
    if not org.publishable:
        left.append(f"{org.name} is marked unsure")
    if entity.kind == "person":
        role = entity.shown("role")
        if role and str(role).strip().casefold() not in FOUNDER:
            node["jobTitle"] = str(role)
            rows.append(("Role", str(role)))
        if entity.shown("works_for") and not entity.works_for(org):
            left.append("works_for, which doesn't match the organization's id or name")
        if not org.publishable or not (entity.founder or entity.works_for(org)):
            return [node], rows, left
        if entity.works_for(org):
            node["worksFor"] = {"@id": org.id}
        if entity.founder:
            company["founder"] = {"@id": entity.id}
        rows.append(("Company name", org.name))
        return [company, node], rows, left
    if entity.kind == "location":
        if org.publishable:
            node["parentOrganization"] = company
            rows.append(("Parent organization", org.name))
        address = {}
        for field, key, label in (("street", "streetAddress", "Street"), ("city", "addressLocality", "Town"),
                                  ("region", "addressRegion", "Region"), ("postal_code", "postalCode", "Postal code")):
            if entity.shown(field):
                address[key] = str(entity.shown(field))
                rows.append((label, address[key]))
        if address:
            node["address"] = {"@type": "PostalAddress", **address}
        if entity.shown("telephone"):
            node["telephone"] = str(entity.shown("telephone"))
            rows.append(("Phone", node["telephone"]))
        return [node], rows, left
    # A service, a product or an article: the thing itself. The fact file says who provides a service and
    # whose site an article is on. It doesn't say who makes a product, so that isn't written.
    if entity.shown("description"):
        node["description"] = str(entity.shown("description"))
        rows.append(("Description", node["description"]))
    link = {"service": "provider", "article": "publisher"}.get(entity.kind)
    if link and org.publishable:
        node[link] = company
        rows.append((link.capitalize(), org.name))
    return [node], rows, left


def _organization(facts: PlanFacts, org: PlanEntity, left: list[str]):
    """The organization, which is hard case 1 when a similar name is listed."""
    rows = [("Name", org.name)]
    node = {"@type": org.shown("type") or "Organization", "@id": org.id, "name": org.name}
    if "home_url" not in org.unsure:
        node["url"] = _abs(facts, org.home_url or "/")
    for field, key, label in (("legal_name", "legalName", "Legal name"), ("description", "description", "Description")):
        value = org.shown(field)
        if value:
            node[key] = str(value)
            rows.append((label, str(value)))
    alts = org.shown("alternate_names")
    if alts:
        node["alternateName"] = alts if isinstance(alts, list) else [str(alts)]
        rows += [("Other name", str(n)) for n in node["alternateName"]]
    confused = org.shown("not_to_be_confused_with")
    if confused:
        first = confused[0]
        node["disambiguatingDescription"] = not_connected(org.name, first["name"])
        rows.append(("Not connected to", first["name"]))
    profiles = org.shown("same_as")
    if profiles:
        node["sameAs"] = profiles if isinstance(profiles, list) else [str(profiles)]
    return [node], rows, left


def not_connected(name: str, other: str) -> str:
    return f"{name} is not connected to {other}."


def _abs(facts: PlanFacts, path: str) -> str:
    if path.startswith("http"):
        return path
    return facts.site.rstrip("/") + (path if path.startswith("/") else "/" + path)


def page_text(entity: PlanEntity, org: PlanEntity, rows: list[tuple[str, str]]) -> str:
    """The same facts in visible sentences. Nothing for a page with nothing confirmed."""
    if not rows:
        return ""
    values = {label: value for label, value in rows}
    name, about = entity.name, f"This page is about {entity.name}."
    if entity.kind == "location":
        address = ", ".join(values[k] for k in ("Street", "Town") if k in values)
        tail = " ".join(values[k] for k in ("Region", "Postal code") if k in values)
        where = ", ".join(p for p in (address, tail) if p)
        text = f"{name} is a location of {org.name}." if "Parent organization" in values else about
        if where:
            text += f" The address is {where}."
        if "Phone" in values:
            text += f" The phone number is {values['Phone']}."
        return text + "\n"
    if entity.kind == "person":
        company, role = values.get("Company name"), values.get("Role")
        at = f" at {company}" if company else ""
        if role:
            return f"{name}'s role{at} is {_sentence(role)}\n"
        if company and entity.founder:
            return f"{name} is {FOUNDER[str(entity.shown('role')).strip().casefold()]} of {company}.\n"
        return (f"{name} works for {company}." if company else about) + "\n"
    if entity.kind != "organization":
        text = about
        if "Provider" in values:
            text = f"{name} is a service from {org.name}."
        elif "Publisher" in values:
            text = f"{name} is an article from {org.name}."
        return text + (f" {_sentence(values['Description'])}" if "Description" in values else "") + "\n"
    parts = [org.name]
    if "Legal name" in values:
        parts.append(f"The registered name is {values['Legal name']}.")
    if "Description" in values:
        parts.append(values["Description"] if values["Description"].endswith(".") else values["Description"] + ".")
    for label, value in rows:
        if label == "Other name":
            parts.append(f"It is also called {value}.")
        if label == "Not connected to":
            parts.append(not_connected(org.name, value))
    return " ".join(parts) + "\n"


def _parity(table, left, line: str) -> str:
    out = ["| Fact | In the markup | In the visible text |", "|---|---|---|"]
    out += [f"| {label}: {value} | {'yes' if in_markup else 'no'} | {'yes' if in_text else 'no'} |"
            for label, value, in_markup, in_text in table]
    out += ["", line, ""]
    if left:
        out += ["Left out as unsure:", ""] + [f"- {item}" for item in left] + [""]
    else:
        out += ["Left out as unsure: none.", ""]
    return "\n".join(out)


def _breadcrumbs(plan: str, page: str, facts: PlanFacts) -> dict:
    data = yaml.load(Path(plan).read_text(encoding="utf-8"), Loader=SafeLoader)
    by_url = {row["url"]: row for row in data.get("pages") or []}
    chain, url = [], page if page.startswith("/") else "/" + page
    seen = set()
    while url and url not in seen:
        seen.add(url)
        chain.append(url)
        url = (by_url.get(url) or {}).get("parent_url") or ""
    chain.reverse()
    items = []
    for i, item in enumerate(chain, start=1):
        items.append({"@type": "ListItem", "position": i, "name": item, "item": _abs(facts, item)})
    return {"@type": "BreadcrumbList", "itemListElement": items}
