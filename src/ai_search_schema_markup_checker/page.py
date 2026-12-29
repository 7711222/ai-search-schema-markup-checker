"""What a crawler sees on one page: the visible text and the JSON-LD blocks."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from bs4 import BeautifulSoup

from .vocab import short

HIDDEN_TAGS = ("script", "style", "noscript", "template", "svg", "head")


@dataclass
class Block:
    index: int
    data: object | None
    error: str = ""


@dataclass
class Parsed:
    soup: BeautifulSoup
    visible_text: str
    script_count: int  # scripts that run (not JSON-LD or other data blocks)
    blocks: list[Block] = field(default_factory=list)
    injects_jsonld: bool = False  # a running script writes JSON-LD into the page
    shown_text: str = ""  # the visible text without parts the HTML itself marks as hidden
    links: list[str] = field(default_factory=list)
    side_text: str = ""  # phone and email links, and picture descriptions: in the HTML, but not words on the page
    tag_manager: bool = False  # loads Google Tag Manager, which often adds JSON-LD after the page loads
    microdata: bool = False  # has labels in an older format this tool doesn't read

    @property
    def nodes(self) -> list[dict]:
        """Top-level typed nodes from every block, with @graph flattened."""
        out: list[dict] = []
        for block in self.blocks:
            out.extend(flatten(block.data))
        return out


def parse_html(html: str) -> Parsed:
    soup = BeautifulSoup(html, "html.parser")
    blocks = []
    scripts = soup.find_all("script")
    jsonld = [s for s in scripts if (s.get("type") or "").split(";")[0].strip().lower() == "application/ld+json"]
    for i, script in enumerate(jsonld, start=1):
        raw = script.string or script.get_text() or ""
        try:
            blocks.append(Block(index=i, data=json.loads(raw)))
        except json.JSONDecodeError as exc:
            blocks.append(Block(index=i, data=None, error=f"line {exc.lineno}: {exc.msg}"))
        except RecursionError:
            blocks.append(Block(index=i, data=None, error="nested too deeply to read"))
    running = [s for s in scripts if _runs(s)]
    writes = [s.string for s in running if "ld+json" in (s.string or "")]
    # Next.js repeats the whole page inside a script, so that copy says nothing when the real JSON-LD is there too.
    injected = any(not blocks or "__next_f" not in text for text in writes)
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    body = BeautifulSoup(html, "html.parser")
    for tag in body.find_all(HIDDEN_TAGS):
        tag.decompose()
    text = " ".join(filter(None, [title, body.get_text(" ", strip=True)]))
    for tag in body.find_all(_marked_hidden):
        if not tag.decomposed:
            tag.decompose()
    shown = " ".join(filter(None, [title, body.get_text(" ", strip=True)]))
    links = [a["href"] for a in soup.find_all("a", href=True)]
    side = [unquote(link.split("?")[0].split(":", 1)[1]) for link in links if link.lower().startswith(("tel:", "mailto:"))]
    side += [img["alt"] for img in soup.find_all("img", alt=True)]
    return Parsed(
        soup=soup, visible_text=text, script_count=len(running), blocks=blocks, injects_jsonld=injected, shown_text=shown,
        links=links, side_text=" | ".join(side),
        tag_manager="googletagmanager.com/gtm.js" in html, microdata=soup.find(attrs={"itemscope": True}) is not None,
    )


def _marked_hidden(tag) -> bool:
    style = re.sub(r"\s", "", tag.get("style") or "").lower()
    return tag.has_attr("hidden") or "display:none" in style or "visibility:hidden" in style


RUNNABLE = {"", "text/javascript", "application/javascript", "module", "text/ecmascript"}


def _runs(script) -> bool:
    return (script.get("type") or "").strip().lower() in RUNNABLE


def flatten(data) -> list[dict]:
    if isinstance(data, list):
        return [node for item in data for node in flatten(item)]
    if not isinstance(data, dict):
        return []
    if "@graph" in data:
        nodes = flatten(data["@graph"])
        if "@type" in data:
            nodes.insert(0, {k: v for k, v in data.items() if k != "@graph"})
        return nodes
    return [data] if "@type" in data else []


def types_of(node: dict) -> list[str]:
    value = node.get("@type", [])
    values = value if isinstance(value, list) else [value]
    return [short(v) for v in values if isinstance(v, str)]


def values(node: dict, prop: str) -> list:
    """All values of a property, accepting 'name', 'schema:name' or the full URL."""
    out = []
    for key, value in node.items():
        if key.startswith("@") or short(key) != prop:
            continue
        out.extend(value if isinstance(value, list) else [value])
    return out


def text_values(node: dict, prop: str) -> list[str]:
    out = []
    for value in values(node, prop):
        if isinstance(value, (str, int, float)) and not isinstance(value, bool):
            out.append(str(value))
        elif isinstance(value, dict) and "@value" in value:
            out.append(str(value["@value"]))
    return out


def walk(node, path: str = ""):
    """Yield (node, path) for this node and every nested dict that has a @type."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            yield from walk(item, f"{path}[{i}]")
        return
    if not isinstance(node, dict):
        return
    if "@type" in node:
        yield node, path or "(root)"
    for key, value in node.items():
        if key.startswith("@") and key != "@graph":
            continue
        yield from walk(value, f"{path}.{short(key)}" if path else short(key))


def url_values(node: dict, prop: str = "url") -> list[str]:
    out = []
    for value in values(node, prop):
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, dict) and isinstance(value.get("@id"), str):
            out.append(value["@id"])
    return out
