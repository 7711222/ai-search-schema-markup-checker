"""Fetch pages the way an AI crawler does: raw HTML, no JavaScript."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from . import __version__
from .safety import private_address

CONTACT_URL = "https://johnstrozier.com"  # where a site owner can ask about this crawler
RETRY_AFTER = 1.0  # seconds
MAX_BYTES = 5_000_000  # of one page, after unpacking
MAX_SECONDS = 30.0  # to read one page
MAX_REDIRECTS = 10
USER_AGENT = f"ai-search-schema-markup-checker/{__version__} (+{CONTACT_URL})"


@dataclass
class Page:
    requested_url: str
    url: str
    status: int
    text: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    error: str = ""
    tries: int = 1

    @property
    def ok(self) -> bool:
        return not self.error and 200 <= self.status < 300

    @property
    def no_answer(self) -> bool:
        """The request failed or the server broke, which a second try may fix. A refusal isn't one of these."""
        return bool(self.error) or self.status >= 500

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")


class Fetcher(Protocol):
    def get(self, url: str) -> Page: ...


class HttpFetcher:
    """Plain HTTP GET with redirects. Each URL is fetched once per run, unless `keep` is off.

    A page can point anywhere, so it can't make this tool open an address on the user's own computer or network.
    Only a site the user named in `own` may be there, such as a test copy on localhost.
    """

    def __init__(self, timeout: float = 20.0, keep: bool = True, transport: httpx.BaseTransport | None = None,
                 own: str = "", is_private=None) -> None:
        self._own = urlsplit(own if "://" in own else "https://" + own).hostname
        self._is_private = is_private or (private_address if transport is None else lambda url: False)
        self._client = httpx.Client(
            follow_redirects=False,  # `_fetch` follows them, so each address is looked at first
            timeout=timeout,
            transport=transport,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        )
        self._keep = keep
        self._cache: dict[str, Page] = {}

    def get(self, url: str) -> Page:
        if url in self._cache:
            return self._cache[url]
        page = self._fetch(url)
        # Every page's result depends on robots.txt, so one unlucky request mustn't decide it.
        if page.no_answer and urlsplit(url).path == "/robots.txt" and page.headers.get("cf-mitigated") != "challenge":
            time.sleep(RETRY_AFTER)
            page = self._fetch(url)
            page.tries = 2
        if self._keep:
            self._cache[url] = page
        return page

    def _fetch(self, url: str) -> Page:
        try:
            request = self._client.build_request("GET", url)
            for _ in range(MAX_REDIRECTS + 1):
                if request.url.host != self._own and self._is_private(str(request.url)):
                    return Page(url, str(request.url), 0, error="not opened, because it's an address on this computer or its network")
                response = self._client.send(request, stream=True)
                try:
                    if response.next_request is None:
                        return self._read(url, response)
                    request = response.next_request
                finally:
                    response.close()
            return Page(url, url, 0, error=f"more than {MAX_REDIRECTS} redirects")
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            return Page(requested_url=url, url=url, status=0, error=f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _read(url: str, response: httpx.Response) -> Page:
        """The page, unless it's too large or too slow. A few packed kilobytes can unfold into gigabytes."""
        page = Page(url, str(response.url), response.status_code, headers={k.lower(): v for k, v in response.headers.items()})
        if "," in response.headers.get("content-encoding", ""):
            page.error = "packed more than once, so it wasn't opened"
            return page
        body, start = bytearray(), time.monotonic()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                if "html" in page.content_type.lower():
                    page.error = f"larger than {MAX_BYTES // 1_000_000} MB"
                    return page
                del body[MAX_BYTES:]  # the start of a long sitemap or robots.txt is enough
                break
            if time.monotonic() - start > MAX_SECONDS:
                page.error = f"still loading after {MAX_SECONDS:g} seconds"
                return page
        page.text = httpx.Response(200, headers={"content-type": page.content_type}, content=bytes(body)).text
        return page

    def close(self) -> None:
        self._client.close()
