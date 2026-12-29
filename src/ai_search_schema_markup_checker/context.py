"""Everything one run knows about the page being checked."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .fetch import Fetcher, Page
from .page import Parsed, parse_html, types_of, url_values, walk
from .vocab import Vocab

IDENTITY_TYPES = ("Organization", "Person")


class NoFetcher:
    """Used for saved files, so a mistake in this code can't go online."""

    def get(self, url: str) -> Page:
        raise RuntimeError(f"a check of a saved file tried to open {url}")


@dataclass
class Context:
    url: str
    page: Page
    parsed: Parsed
    fetcher: Fetcher
    vocab: Vocab
    lookups: bool = True  # outside lookups such as Wikidata and GLEIF
    offline: bool = False  # a saved file: nothing may be fetched

    @classmethod
    def build(cls, url: str, fetcher: Fetcher, vocab: Vocab, lookups: bool = True) -> "Context":
        page = fetcher.get(url)
        return cls(url, page, parse_html(page.text if page.ok else ""), fetcher, vocab, lookups)

    @classmethod
    def from_file(cls, text: str, url: str, vocab: Vocab) -> "Context":
        """A saved page. Its address comes from the caller, or from the page's own canonical link."""
        parsed = parse_html(text)
        if not url:
            canonical = parsed.soup.find("link", rel="canonical", href=True)
            url = canonical["href"] if canonical else ""
        return cls(url, Page(url, url, 200, text, {"content-type": "text/html"}), parsed, NoFetcher(), vocab, lookups=False, offline=True)

    @property
    def origin(self) -> str:
        """The site's address, or "" for a saved file that doesn't say."""
        parts = urlsplit(self.page.url or self.url)
        if not parts.netloc:
            return ""
        return f"{parts.scheme}://{parts.netloc}"

    def absolute(self, path: str) -> str:
        return urljoin(self.origin + "/", path)

    @property
    def path(self) -> str:
        parts = urlsplit(self.page.url or self.url)
        return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

    def is_identity(self, node: dict) -> bool:
        return any(self.vocab.is_a(t, base) for t in types_of(node) for base in IDENTITY_TYPES)

    def identity_nodes(self) -> list[dict]:
        return [n for n in self.parsed.nodes if self.is_identity(n)]

    def full(self, value):
        """The entry a bare {"@id": ...} points to in this page's labels, or the value itself."""
        if isinstance(value, dict) and set(value) == {"@id"}:
            return next((n for top in self.parsed.nodes for n, _ in walk(top) if n.get("@id") == value["@id"]), value)
        return value

    def main_identity(self) -> dict | None:
        """The node that describes the site's owner: the identity node whose url is this site."""
        nodes = self.identity_nodes()
        own = [n for n in nodes if any(same_site(u, self.origin) for u in url_values(n))]
        return (own or nodes or [None])[0]


def site_key(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def same_site(a: str, b: str) -> bool:
    return bool(a) and bool(b) and site_key(a) == site_key(b)

