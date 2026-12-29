"""Level 1, Described: does the site say who the company is in machine labels,
and do the labels match what people see?"""

from __future__ import annotations

import html
from collections import defaultdict
from urllib.parse import urlsplit

from .context import Context, site_key
from .model import Check
from .page import text_values, types_of, url_values, values, walk
from .parity import schema_matches_page
from .vocab import is_external, short

SCHEMA_DOCS = "https://schema.org/docs/releases.html"
JSONLD_SPEC = "https://www.w3.org/TR/json-ld11/"
GOOGLE_ORG = "https://developers.google.com/search/docs/appearance/structured-data/organization"


def run(ctx: Context) -> list[Check]:
    present = jsonld_present(ctx)
    checks = [present]
    if present.errors and not ctx.parsed.nodes:
        present.not_checked = "everything that needs working labels: who they name, whether they match the page, and all of L2."
        return checks
    checks += [
        identity_node(ctx),
        vocabulary(ctx),
        connected_graph(ctx),
        no_conflicts(ctx),
        schema_matches_page(ctx),
    ]
    return checks


def jsonld_present(ctx: Context) -> Check:
    check = Check(
        "jsonld-present", 1, "The page has readable JSON-LD",
        "JSON-LD is the hidden label that tells search engines who the company is. "
        "A block with a syntax error is thrown away whole.",
        [JSONLD_SPEC, "https://vercel.com/blog/the-rise-of-the-ai-crawler"],
        fix="Put one JSON-LD block in the HTML your server sends. `proof build` can write it for you.",
    )
    blocks = ctx.parsed.blocks
    if ctx.parsed.injects_jsonld:
        check.warning("A script on the page writes JSON-LD after it loads. AI crawlers don't run scripts, "
                      "so they never see that part. Put it in the HTML itself.")
    elif not blocks and ctx.parsed.tag_manager:
        check.warning("This page loads Google Tag Manager, which can add JSON-LD after the page loads. If yours comes from there, "
                      "AI crawlers never see it. Put it in the HTML itself.")
    if not blocks and ctx.parsed.microdata:
        check.by_hand("The page has labels in another format (microdata). This tool doesn't read them.")
    if not blocks:
        check.error("No JSON-LD found in the raw HTML. If a plugin or script adds it, AI crawlers never see it.")
        return check
    for block in blocks:
        if block.error:
            check.error(f"JSON-LD block {block.index} isn't valid JSON ({block.error}), so machines ignore all of it.")
            continue
        contexts = _contexts(block.data)
        if not any("schema.org" in c for c in contexts):
            check.warning(f"JSON-LD block {block.index} doesn't declare the schema.org @context.")
    good = [b for b in blocks if not b.error]
    check.summary = f"{len(good)} of {len(blocks)} JSON-LD blocks parse; {len(ctx.parsed.nodes)} top-level nodes."
    return check


def identity_node(ctx: Context) -> Check:
    check = Check(
        "identity-node", 1, "One node says who owns the site",
        "An Organization (or Person) node with a name, the site's URL and a stable @id is the "
        "anchor every other fact hangs on. The @id lets other nodes and pages point to the same company.",
        [GOOGLE_ORG, "https://www.w3.org/TR/json-ld11/#node-identifiers"],
        fix="Keep one main company entry in the labels, with its name, its web address and an @id that never changes.",
    )
    node = ctx.main_identity()
    if node is None:
        check.error("No Organization or Person node found, so nothing tells machines who is behind the site.")
        return check
    label = "/".join(types_of(node))
    if not text_values(node, "name"):
        check.error(f"The {label} node has no name.")
    if not node.get("@id"):
        check.error(f"The {label} node has no @id. Give it a stable one, such as {ctx.origin or 'https://your-site.example'}/#organization.")
    url = url_values(node)
    if not url:
        check.warning(f"The {label} node has no url.")
    elif not ctx.origin:
        check.not_checked = "whether the labels name this site's own address. Give the page's address after the command to check it."
    elif site_key(url[0]) != site_key(ctx.origin):
        check.warning(f"The {label} node's url ({url[0]}) isn't this site.")
    rivals = _rival_owners(ctx)
    if len(rivals) > 1:
        check.warning(f"{len(rivals)} companies in the labels give this site as their own: {', '.join(rivals)}. "
                      "Machines can't tell which one owns it. Say how they are related, or keep one.")
    names = ", ".join(text_values(node, "name")) or "(no name)"
    check.summary = f"{label}: {html.unescape(names)}"
    return check


RELATIONS = ("parentOrganization", "subOrganization", "department", "branchOf", "memberOf", "worksFor")


def _rival_owners(ctx: Context) -> list[str]:
    """Differently named companies that each give this site's home page as their url, with nothing saying how they relate."""
    found: dict[str, str] = {}
    for node in ctx.identity_nodes():
        home = any(site_key(u) == site_key(ctx.origin) and not urlsplit(u).path.strip("/") for u in url_values(node))
        person = any(ctx.vocab.is_a(t, "Person") for t in types_of(node))
        related = any(values(node, r) for r in RELATIONS)
        for name in text_values(node, "name")[:1]:
            if ctx.origin and home and not person and not related:
                found.setdefault(node.get("@id") or _norm(name), name)
    return list({_norm(name): name for name in found.values()}.values())


def vocabulary(ctx: Context) -> Check:
    check = Check(
        "vocabulary", 1, "The labels use only words schema.org knows",
        "A misspelled type, or a property used on a type it doesn't belong to, is a label machines can't "
        "use. Validators often let these through.",
        [SCHEMA_DOCS, f"https://schema.org/version/{ctx.vocab.version}/"],
        fix="Correct the spelling, or move the fact to a property that belongs to that type.",
    )
    if not ctx.vocab.pending:
        check.not_checked = "whether a word is still \"pending\" at schema.org. The list built into this tool doesn't say."
    vocab = ctx.vocab
    external: set[str] = set()
    seen: set[tuple[str, str]] = set()
    for top in ctx.parsed.nodes:
        for node, path in walk(top):
            types = types_of(node)
            known = [t for t in types if vocab.is_class(t)]
            for t in types:
                if is_external(t):
                    external.add(t)
                elif not vocab.is_class(t):
                    _once(check, seen, ("type", t), "error", f'Unknown type "{t}" at {path}.')
                elif t in vocab.pending:
                    _once(check, seen, ("pending", t), "warning", f'Type "{t}" is still "pending" in schema.org, not part of the core.')
            if not known:
                continue
            for key in node:
                if key.startswith("@"):
                    continue
                prop = short(key)
                if is_external(key):
                    external.add(key)
                    continue
                where = f"{'/'.join(types)} at {path}"
                if not vocab.is_property(prop):
                    _once(check, seen, ("prop", prop, where), "error", f'Unknown property "{prop}" on {where}.')
                    continue
                if not vocab.allowed_on(prop, known):
                    domains = sorted(vocab.domains.get(prop, set()))
                    hint = ", ".join(domains[:4]) + (" …" if len(domains) > 4 else "")
                    _once(check, seen, ("domain", prop, where), "error",
                          f'"{prop}" isn\'t a property of {"/".join(known)} in schema.org {vocab.version} '
                          f"(it belongs to {hint}). Found on {where}.")
                if prop in vocab.superseded_by:
                    _once(check, seen, ("old", prop), "warning",
                          f'"{prop}" has been replaced by "{vocab.superseded_by[prop]}".')
                elif prop in vocab.pending:
                    _once(check, seen, ("pending", prop), "warning",
                          f'"{prop}" is still "pending" in schema.org, not part of the core.')
    if external:
        check.info("Terms from other vocabularies weren't checked: " + ", ".join(sorted(external)[:8]))
    return check


def connected_graph(ctx: Context) -> Check:
    check = Check(
        "connected-graph", 1, "Everything in the labels connects to the company",
        "Nodes that don't point to the company (by @id) read to machines as separate, unrelated things.",
        ["https://www.w3.org/TR/json-ld11/#node-identifiers"],
        fix="Point each entry at the company's @id, for example as its publisher or provider.",
    )
    nodes = ctx.parsed.nodes
    main = ctx.main_identity()
    if main is None or len(nodes) < 2:
        return check
    parent = list(range(len(nodes)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        parent[find(a)] = find(b)

    owner: dict[str, int] = {}
    for i, node in enumerate(nodes):
        for sub, _ in walk(node):
            if isinstance(sub.get("@id"), str):
                owner.setdefault(sub["@id"], i)
    for i, node in enumerate(nodes):
        for ref in _references(node):
            if ref in owner:
                union(i, owner[ref])
        if isinstance(node.get("@id"), str) and node["@id"] in owner:
            union(i, owner[node["@id"]])
    root = find(nodes.index(main))
    for i, node in enumerate(nodes):
        if find(i) != root:
            label = "/".join(types_of(node))
            name = (text_values(node, "name") or [node.get("@id", "")])[0]
            check.warning(f'The {label} node "{name}" isn\'t connected to the company node.')
    if not check.findings:
        check.summary = f"All {len(nodes)} top-level nodes connect to the company node."
    return check


def no_conflicts(ctx: Context) -> Check:
    check = Check(
        "no-conflicts", 1, "The labels don't contradict each other",
        "When a theme, a plugin and an old snippet each describe the company, they often disagree on the "
        "name or phone number. Machines then can't tell which is right.",
        [GOOGLE_ORG],
        fix="Find out which plugin or theme writes each entry, turn off the extra one, and keep one set of facts.",
    )
    groups: dict[str, list[dict]] = defaultdict(list)
    for node in ctx.identity_nodes():
        key = node.get("@id") or _norm((text_values(node, "name") or [""])[0])
        if key:
            groups[key].append(node)
    for key, members in groups.items():
        if len(members) < 2:
            continue
        for prop in ("name", "legalName", "telephone", "email", "url"):
            getter = url_values if prop == "url" else (lambda n, p=prop: text_values(n, p))
            found = {v.strip() for m in members for v in getter(m) if v.strip()}
            normalized = {_norm_for(prop, v) for v in found}
            if len(normalized) > 1:
                check.error(f'{len(members)} nodes describe "{key}" but disagree on {prop}: ' + " vs ".join(sorted(found)))
    # A Person and an Organization sharing a name is normal (a consultant and their firm).
    # Two Organizations, or two Persons, with one name and different @ids read as two entities.
    by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
    for node in ctx.identity_nodes():
        if isinstance(node.get("@id"), str):
            kind = "Person" if any(ctx.vocab.is_a(t, "Person") for t in types_of(node)) else "Organization"
            for name in text_values(node, "name"):
                by_name[(kind, _norm(name))].add(node["@id"])
    for (kind, _), ids in by_name.items():
        if len(ids) > 1:
            check.warning(f"{len(ids)} {kind} nodes share one name but have different @ids, so they read as "
                          "separate entities: " + ", ".join(sorted(ids)))
    return check


def _references(node) -> list[str]:
    refs: list[str] = []
    if isinstance(node, list):
        for item in node:
            refs += _references(item)
    elif isinstance(node, dict):
        if set(node) == {"@id"} and isinstance(node["@id"], str):
            return [node["@id"]]
        for key, value in node.items():
            if not key.startswith("@"):
                refs += _references(value)
    return refs


def _contexts(data) -> list[str]:
    if isinstance(data, list):
        return [c for item in data for c in _contexts(item)]
    if not isinstance(data, dict):
        return []
    ctx = data.get("@context", "")
    items = ctx if isinstance(ctx, list) else [ctx]
    out = []
    for item in items:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            out += [v for v in item.values() if isinstance(v, str)]
    return out


def _norm_for(prop: str, value: str) -> str:
    if prop == "telephone":
        return "".join(ch for ch in value if ch.isdigit())[-10:]
    if prop == "url":
        return site_key(value) + "/" + value.split("://", 1)[-1].split("/", 1)[-1].strip("/")
    return _norm(value)


def _norm(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _once(check: Check, seen: set, key: tuple, severity: str, message: str) -> None:
    if key in seen:
        return
    seen.add(key)
    getattr(check, severity)(message)
