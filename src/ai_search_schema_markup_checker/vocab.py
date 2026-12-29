"""The schema.org vocabulary, pinned to one release so results can be re-run."""

from __future__ import annotations

import json
import os
from pathlib import Path

VERSION = "30.1"
URL = (
    "https://raw.githubusercontent.com/schemaorg/schemaorg/main/data/releases/"
    f"{VERSION}/schemaorg-current-https.jsonld"
)
PENDING = "https://pending.schema.org"
_PREFIXES = ("https://schema.org/", "http://schema.org/", "schema:")


def bundled_path(name: str = "schemaorg-terms.json") -> Path:
    """A catalog file that ships with the tool. By default the schema.org names, for when nothing can be downloaded."""
    inside = Path(__file__).parent / name  # an installed package
    return inside if inside.exists() else Path(__file__).parents[2] / "catalog" / name


def default_cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "ai-search-schema-markup-checker" / f"schemaorg-{VERSION}.jsonld"


def short(term: str) -> str:
    """'https://schema.org/Organization' or 'schema:Organization' -> 'Organization'."""
    for prefix in _PREFIXES:
        if term.startswith(prefix):
            return term[len(prefix):]
    return term


def is_external(term: str) -> bool:
    """A term from another vocabulary (a full URL or a prefixed name)."""
    return short(term) == term and (":" in term or "/" in term)


def _ids(value) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [short(item["@id"]) for item in items if isinstance(item, dict) and "@id" in item]


class Vocab:
    def __init__(self, graph: list[dict], version: str = VERSION) -> None:
        self.version = version
        self.parents: dict[str, list[str]] = {}
        self.pending: set[str] = set()
        self.domains: dict[str, set[str]] = {}
        self.superseded_by: dict[str, str] = {}
        self.members: set[str] = set()  # enumeration members such as Monday
        self._ancestors: dict[str, frozenset[str]] = {}
        for node in graph:
            term = short(node.get("@id", ""))
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if node.get("schema:isPartOf", {}).get("@id") == PENDING:
                self.pending.add(term)
            for replacement in _ids(node.get("schema:supersededBy"))[:1]:
                self.superseded_by[term] = replacement
            if "rdfs:Class" in types:
                self.parents[term] = _ids(node.get("rdfs:subClassOf"))
            elif "rdf:Property" in types:
                self.domains[term] = set(_ids(node.get("schema:domainIncludes")))
            else:
                self.members.add(term)

    @classmethod
    def load(cls, path: Path) -> "Vocab":
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if "types" in data:  # the bundled list, which doesn't say which terms are "pending"
            vocab = cls([], "latest")
            vocab.parents = data["types"]
            vocab.domains = {name: set(p["domain"]) for name, p in data["properties"].items()}
            vocab.superseded_by = {name: p["superseded_by"] for name, p in data["properties"].items() if p["superseded_by"]}
            return vocab
        return cls(data["@graph"])

    def is_class(self, term: str) -> bool:
        return short(term) in self.parents

    def is_property(self, term: str) -> bool:
        return short(term) in self.domains

    def ancestors(self, term: str) -> frozenset[str]:
        term = short(term)
        if term not in self._ancestors:
            seen: set[str] = set()
            stack = [term]
            while stack:
                current = stack.pop()
                if current not in seen:
                    seen.add(current)
                    stack.extend(self.parents.get(current, []))
            self._ancestors[term] = frozenset(seen)
        return self._ancestors[term]

    def is_a(self, term: str, base: str) -> bool:
        return base in self.ancestors(term)

    def allowed_on(self, prop: str, types: list[str]) -> bool:
        domains = self.domains.get(short(prop), set())
        return any(domains & self.ancestors(t) for t in types)

