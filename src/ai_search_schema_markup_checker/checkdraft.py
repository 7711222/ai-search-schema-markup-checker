"""Check a built page against the fact file. Local files only.

Every fact in the markup is compared with the entity it describes, so a real phone number on the wrong
location's page is caught, not only a made-up one.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .build import _abs, not_connected, page_graph, page_text, whole
from .facts import FactError, PlanEntity, PlanFacts, load_plan
from .safety import unsafe_copy
from .vocab import Vocab, bundled_path

# schema.org property -> field in the fact file. Any other property looks for its own name: areaServed -> area_served.
FIELDS = {"headline": "name", "legalName": "legal_name", "alternateName": "alternate_names", "streetAddress": "street",
          "addressLocality": "city", "addressRegion": "region", "postalCode": "postal_code", "addressCountry": "country",
          "jobTitle": "role"}
KINDS = {"organization": ("Organization",), "location": ("Organization", "Place"), "person": ("Person",),
         "service": ("Service",), "product": ("Product",), "article": ("Article",)}
NOT_FACTS = {"id", "source", "status", "unsure", "unsure_note"}
SCRIPT = re.compile(r'\s*<script type="application/ld\+json">(.*)</script>\s*', re.S)
CONTEXTS = ("https://schema.org", "https://schema.org/", "http://schema.org", "http://schema.org/")
CRUMB_KEYS = {"@type", "@id", "itemListElement", "position", "name", "item"}


class DraftError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def check_draft(folder: str, facts_path: str) -> list[str]:
    """Stop with every problem found. Otherwise return the reworded sentences, which only a person can check."""
    root = Path(folder)
    try:
        markup = json.loads((root / "snippet.jsonld").read_text(encoding="utf-8"))
        visible = (root / "visible.md").read_text(encoding="utf-8")
        snippet = root / "snippet.html"
        pasted = snippet.read_text(encoding="utf-8") if snippet.exists() else None
        facts = load_plan(facts_path)
    except OSError as exc:
        raise DraftError([f"Couldn't read the draft: {exc.strerror}."]) from exc
    except json.JSONDecodeError:
        raise DraftError(["snippet.jsonld isn't valid JSON."]) from None
    except UnicodeDecodeError:
        raise DraftError(["A draft file isn't saved as UTF-8 text."]) from None
    except FactError as exc:
        raise DraftError([f"Fact file: {problem}" for problem in exc.problems]) from exc
    draft = _Draft(facts, visible)
    draft.check(markup)
    if pasted is not None and not _same_markup(pasted, markup):
        draft.problems.append("snippet.html doesn't hold the same markup as snippet.jsonld, and nothing else. snippet.html "
                              "is the file people paste, so the two must match.")
    draft.problems += [f"The visible text holds {code}, which could run code or load something on the page. Take it out."
                       for code in unsafe_copy(visible)]
    if draft.problems:
        raise DraftError(list(dict.fromkeys(draft.problems)))
    return draft.reworded()


def _same_markup(pasted: str, markup) -> bool:
    """The file is one block with this markup. "</" or "<!--" inside it could end the block early and start a script."""
    block = SCRIPT.fullmatch(pasted)
    if not block or "</" in block[1] or "<!--" in block[1]:
        return False
    try:
        return json.loads(block[1]) == markup
    except json.JSONDecodeError:
        return False


class _Draft:
    def __init__(self, facts: PlanFacts, visible: str) -> None:
        self.facts, self.visible = facts, re.sub(r"<!--.*?-->", " ", visible, flags=re.S)  # a comment isn't visible
        self.vocab = Vocab.load(bundled_path())
        self.org = facts.of("organization")[0]
        self.by_id = {entity.id: entity for entity in facts.entities}
        self.used: list[PlanEntity] = []
        self.own_ids: set[str] = set()  # @ids the draft gives to things that aren't in the fact file, such as the page
        self.problems: list[str] = []
        self.crumbs: list[str] = []

    def check(self, markup) -> None:
        nodes = markup.get("@graph", markup) if isinstance(markup, dict) else markup
        nodes = nodes if isinstance(nodes, list) else [nodes]
        nodes = [n for n in nodes if not isinstance(n, dict) or set(n) - {"@context"}]
        if not [n for n in nodes if not (isinstance(n, dict) and n.get("@type") == "BreadcrumbList")]:
            self.problems.append("The markup is empty. There is nothing to publish.")
        self.own_ids = {n["@id"] for n in _dicts(nodes) if isinstance(n.get("@id"), str) and "@type" in n
                        and not self._describes_an_entity(self._types(n))} - set(self.by_id)
        for item in _dicts(markup):
            if "@context" in item and item["@context"] not in CONTEXTS:
                self.problems.append("@context must be https://schema.org. Another one can change what every fact means.")
        for ident in self.own_ids:
            if not ident.startswith(("#", self.facts.site.rstrip("/") + "/")):
                self.problems.append(f'The @id "{ident}" is not on the owner\'s own site.')
        for node in nodes:
            if isinstance(node, dict):
                self._node(node, None, "")
            else:
                self.problems.append("The markup holds something that isn't a schema.org item.")
        if nodes and not self.used and not self.problems:
            self.problems.append("The markup doesn't describe anything in the fact file.")
        self._visible_text()

    # The markup

    def _types(self, node: dict) -> list[str]:
        kinds = node.get("@type", [])
        return [str(k) for k in (kinds if isinstance(kinds, list) else [kinds])]

    def _describes_an_entity(self, types: list[str]) -> bool:
        return any(self.vocab.is_a(t, base) for t in types for bases in KINDS.values() for base in bases)

    def _node(self, node: dict, owner: PlanEntity | None, prop: str) -> None:
        """Check one item. `owner` is the entity it sits inside, and `prop` is the property that holds it."""
        types = self._types(node)
        if "BreadcrumbList" in types:
            return self._breadcrumbs(node)
        if set(node) == {"@id"}:
            return self._link(node["@id"], owner, prop)
        if not types:
            self.problems.append("An item in the markup has no @type.")
        for kind in types:
            if not self.vocab.is_class(kind):
                self.problems.append(f'Unknown type "{kind}".')
        for key in node:
            if key.startswith("@") and key not in ("@context", "@id", "@type"):
                self.problems.append(f'"{key}" can\'t be checked. Write the facts as plain properties.')
        entity = self._entity(node, types)
        if entity:
            if not entity.publishable:
                self.problems.append(f"{entity.name} is marked unsure in the fact file, so it can't be published yet.")
            if entity not in self.used:
                self.used.append(entity)
            self._link(entity.id, owner, prop)
            owner = entity
        elif "@id" in node and node["@id"] not in self.own_ids:
            self.problems.append(f'The @id "{node["@id"]}" is not in the fact file.')
        elif self._describes_an_entity(types) and not (owner and self._known(node.get("name"), owner, prop)):
            self.problems.append(f'The {types[0]} "{node.get("name", "")}" is in the markup but not in the fact file.')
        elif self._describes_an_entity(types):
            self._see(node["name"], "name")  # such as a town the fact file lists under area_served
            node = {k: v for k, v in node.items() if k != "name"}
        for key, value in node.items():
            if key.startswith("@"):
                continue
            if not self.vocab.is_property(key):
                self.problems.append(f'Unknown property "{key}".')
            elif types and all(map(self.vocab.is_class, types)) and not self.vocab.allowed_on(key, types):
                self.problems.append(f'The property "{key}" can\'t be used on {" or ".join(types)}.')
            for item in value if isinstance(value, list) else [value]:
                if isinstance(item, dict):
                    self._node(item, owner, key)
                elif item is not None and item != "":
                    self._value(key, item, owner)

    def _entity(self, node: dict, types: list[str]) -> PlanEntity | None:
        """The entity an item describes: by its @id, or by its name when it has none."""
        fits = [e for e in self.facts.entities
                if any(self.vocab.is_a(t, base) for t in types for base in KINDS[e.kind])]
        if "@id" in node:
            entity = self.by_id.get(node["@id"])
            if entity and entity not in fits and types and all(map(self.vocab.is_class, types)):
                self.problems.append(f"{entity.name} is listed as {entity.kind} in the fact file, not as {' or '.join(types)}.")
            return entity
        return next((e for e in fits if e.name == node.get("name", node.get("headline"))), None)

    def _link(self, target, owner: PlanEntity | None, prop: str) -> None:
        """A pointer from one entity to another, such as worksFor, has to be true in the fact file."""
        if not prop or target in self.own_ids:
            return
        entity = self.by_id.get(target)
        if entity is None:
            self.problems.append(f'"{prop}" points to "{target}", which is not in the fact file.')
            return
        if not (entity.publishable and self._related(prop, owner, entity)):
            self.problems.append(f'The markup says {entity.name} is the "{prop}" of '
                                 f"{owner.name if owner else 'the page'}. The fact file doesn't confirm that.")

    def _related(self, prop: str, owner: PlanEntity | None, entity: PlanEntity) -> bool:
        kind = owner.kind if owner else "page"
        if prop in ("mainEntity", "mainEntityOfPage", "about", "isPartOf"):
            return True  # says what the page covers, not a fact about the business
        if prop == "founder":
            return kind == "organization" and entity.founder
        if prop == "worksFor":
            return kind == "person" and entity is self.org and owner.works_for(entity)
        if prop == "employee":
            return kind == "organization" and entity.works_for(owner)
        if prop == "parentOrganization" and kind == "location":
            return entity is self.org
        if prop in ("department", "subOrganization", "location") and kind == "organization":
            return entity.kind == "location"
        if prop in ("provider", "offeredBy") and kind == "service":
            return entity is self.org
        if prop == "publisher" and kind in ("article", "page"):
            return entity is self.org
        if prop == "itemOffered" and kind in ("organization", "page"):
            return entity.kind in ("service", "product")
        # Anything else, such as a product's manufacturer, has to be written in the fact file.
        return owner is not None and bool({entity.id, entity.name} & set(self._facts(owner, prop)))

    def _breadcrumbs(self, node: dict) -> None:
        for item in _dicts(node):
            for key in set(item) - CRUMB_KEYS:
                self.problems.append(f'A breadcrumb can\'t hold "{key}".')
            link = item.get("item")
            link = link.get("@id") if isinstance(link, dict) else link
            if item.get("name") and str(item["name"]) not in str(link):  # `build` uses the path as the name
                self.crumbs.append(f"Breadcrumb: {item['name']}")
            if link is not None and not str(link).startswith(self.facts.site.rstrip("/") + "/"):
                self.problems.append(f'The breadcrumb "{link}" is not on the owner\'s own site.')

    # One value

    def _value(self, prop: str, value, owner: PlanEntity | None) -> None:
        text = str(value)
        if prop == "position":
            return
        if not self._known(value, owner, prop):
            self.problems.append(self._why(text, prop, owner))
        if not isinstance(value, bool) and not text.startswith(("http://", "https://")):
            self._see(text, prop)

    def _see(self, text: str, prop: str) -> None:
        if whole(text, self.visible):
            return
        if prop == "name":
            self.problems.append(f'The name "{text}" is spelled differently in the markup and the visible text.')
        self.problems.append(f'The fact "{text}" is in the markup but not in the visible text.')

    def _known(self, value, owner: PlanEntity | None, prop: str) -> bool:
        owners = [owner] if owner else [e for e in self.facts.entities if e.publishable]
        if prop == "url" and owner is None and str(value).startswith(self.facts.site.rstrip("/") + "/"):
            return True  # a page's own address
        if prop == "disambiguatingDescription":
            return any(self._says_who_it_is_not(str(value), entity) for entity in owners)
        return any(_flat(value) == _flat(fact) for entity in owners for fact in self._facts(entity, prop))

    def _facts(self, entity: PlanEntity, prop: str) -> list[str]:
        if prop == "url":
            return [_abs(self.facts, entity.home_url or "/")] if "home_url" not in entity.unsure else []
        return _scalars(entity.shown(FIELDS.get(prop) or re.sub(r"(?<!^)(?=[A-Z])", "_", prop).lower()))

    def _says_who_it_is_not(self, text: str, entity: PlanEntity) -> bool:
        """Only the approved wording passes, because code can't tell whether another wording is true."""
        confused = entity.shown("not_to_be_confused_with") or []
        for item in confused if isinstance(confused, list) else []:
            text = _flat(text).replace(not_connected(entity.name, _flat(item.get("name", ""))), "")
        return bool(confused) and not text.strip()

    def _why(self, text: str, prop: str, owner: PlanEntity | None) -> str:
        if owner and _flat(text) in _held_back(owner):
            return f'The fact "{text}" is marked unsure in the fact file, so it can\'t be published yet.'
        for entity in self.facts.entities:
            if owner and entity is not owner and _flat(text) in map(_flat, self._facts(entity, prop)):
                return f'The fact "{text}" ({prop}) belongs to {entity.name}, not to {owner.name}.'
        return f'The fact "{text}" ({prop}) is in the markup but not in the fact file.'

    # The visible text

    def _visible_text(self) -> None:
        """Held-back facts, and numbers nobody confirmed. Reworded sentences are for a person: see `reworded`."""
        rest = " ".join(re.sub(r"^\s*\d+[.)]\s", " ", self.visible, flags=re.M).split())  # without list numbers
        entities = self.used or [self.org]
        confirmed = {_flat(v) for e in entities if e.publishable for field in e.fields if field not in NOT_FACTS
                     for v in _scalars(e.shown(field))}
        for value in sorted(confirmed, key=len, reverse=True):
            rest = _without(value, rest)
        for value in {v for e in entities for v in _held_back(e)} - confirmed:
            if re.search(r"\w", value) and whole(value, rest):
                self.problems.append(f'The visible text says "{value}", which is marked unsure in the fact file.')
                rest = _without(value, rest)
        for number in re.findall(r"\S*\d\S*", re.sub(r"<[^>]+>", " ", rest)):  # without tags such as <h2>
            self.problems.append(f'The visible text says "{number.strip(".,;:!?()")}", which is not in the fact file '
                                 f"for {' or '.join(e.name for e in entities)}.")

    def reworded(self) -> list[str]:
        written = set()
        for entity in self.used:
            _, rows, _ = page_graph(self.facts, entity, self.org)
            written |= set(_sentences(page_text(entity, self.org, rows)))
        return [s for s in _sentences(self.visible) if s not in written] + self.crumbs


def _held_back(entity: PlanEntity) -> set[str]:
    fields = entity.unsure if entity.publishable else [f for f in entity.fields if f not in NOT_FACTS]
    return {_flat(value) for field in fields for value in _scalars(entity.fields.get(field))}


def _without(value: str, text: str) -> str:
    return re.sub(rf"(?<![^\W_]){re.escape(value)}(?![^\W_])", " ", text) if value else text


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", " ".join(text.split())) if re.search(r"\w", s)]


def _flat(value) -> str:
    return " ".join(str(value).split())


def _scalars(value) -> list[str]:
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [text for item in value for text in _scalars(item)]
    return [] if value is None or value == "" else [str(value)]


def _dicts(value):
    """Every item in the markup, however deep."""
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _dicts(item)
