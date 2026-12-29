import json
from pathlib import Path

import pytest

from ai_search_schema_markup_checker import vocab
from ai_search_schema_markup_checker.fetch import Page

FIXTURES = Path(__file__).parent / "fixtures"


class FakeFetcher:
    """Serves pages from a dict; anything else is a 404."""

    def __init__(self, pages: dict[str, tuple[int, str] | str]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def get(self, url: str) -> Page:
        self.requested.append(url)
        entry = self.pages.get(url)
        if entry is None:
            return Page(url, url, 404, "", {"content-type": "text/html"})
        status, body = entry if isinstance(entry, tuple) else (200, entry)
        kind = "text/plain" if url.endswith(".txt") else "application/xml" if url.endswith(".xml") else "text/html"
        if "api." in url or "Special:EntityData" in url:
            kind = "application/json"
        return Page(url, url, status, body, {"content-type": kind})


@pytest.fixture(scope="session")
def schema():
    """The downloaded vocabulary when this computer has it, otherwise the list that ships with the tool."""
    path = vocab.default_cache_path()
    return vocab.Vocab.load(path if path.exists() else vocab.bundled_path())


def html(jsonld=None, body="", head="", raw_jsonld=None):
    blocks = ""
    for item in (jsonld if isinstance(jsonld, list) and jsonld and isinstance(jsonld[0], dict) and "@context" in jsonld[0] else [jsonld] if jsonld else []):
        blocks += f'<script type="application/ld+json">{json.dumps(item)}</script>'
    if raw_jsonld:
        blocks += f'<script type="application/ld+json">{raw_jsonld}</script>'
    return f"<html><head><title>Acme Valve Co</title>{head}{blocks}</head><body>{body}</body></html>"


SITE = "https://acme-valve.example"
ROBOTS_OK = "User-agent: *\nAllow: /\nSitemap: https://acme-valve.example/sitemap.xml\n"
SITEMAP = '<?xml version="1.0"?><urlset><url><loc>https://acme-valve.example/</loc></url></urlset>'
BODY = (
    "<h1>Acme Valve Co</h1><p>Acme Valve Co makes industrial ball valves for water plants. "
    "Founded in 1987. Call (614) 555-0142 or write sales@acme-valve.example. "
    "Our plant is at 400 West Main Street, Columbus, Ohio 43215. "
    "Acme Valve Co is not the Acme Valve Repair shop in Texas; we make valves, we don't repair them. "
    "We serve municipal water, wastewater and chemical plants across North America with valves "
    "built to order and tested before they ship.</p>"
)
ORG = {
    "@context": "https://schema.org",
    "@type": "Organization",
    "@id": f"{SITE}/#organization",
    "name": "Acme Valve Co",
    "url": f"{SITE}/",
    "telephone": "+1-614-555-0142",
    "email": "sales@acme-valve.example",
    "foundingDate": "1987",
    "address": {
        "@type": "PostalAddress",
        "streetAddress": "400 W Main St",
        "addressLocality": "Columbus",
        "addressRegion": "OH",
        "postalCode": "43215",
    },
    "sameAs": ["https://www.linkedin.com/company/acme-valve-example"],
    "disambiguatingDescription": "Acme Valve Co is not the Acme Valve Repair shop in Texas; we make valves, we don't repair them.",
}


def site(page_html, robots=ROBOTS_OK, extra=None):
    pages = {f"{SITE}/": page_html, f"{SITE}/robots.txt": robots, f"{SITE}/sitemap.xml": SITEMAP,
             "https://www.linkedin.com/company/acme-valve-example": (999, "")}
    pages.update(extra or {})
    return FakeFetcher(pages)
