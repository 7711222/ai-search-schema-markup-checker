"""Layer pages, written from catalog/layers.yaml. Ratings are copied, never changed.

Regenerate the pages from the repo root with: python3 -m ai_search_schema_markup_checker.layers
catalog/validate_catalog.py checks the catalog itself; this module only reads it.
"""

from __future__ import annotations

from pathlib import Path

import yaml

LAYERS_FILE = Path("catalog/layers.yaml")
LAYERS_DIR = Path("layers")
KINDS = {
    "record": "Record. A third party holds the fact. The business can claim it, correct it and keep it current, but cannot write it.",
    "on-site": "On-site. The business publishes it on its own site.",
    "access": "Access. It lets crawlers reach the pages. Access is a precondition, not proof.",
}


def load(path: str | Path = LAYERS_FILE) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def page_path(layer: dict, root: str | Path = LAYERS_DIR) -> Path:
    return Path(root) / f"{layer['number']:02d}-{layer['id']}.md"


def render(layer: dict, reviewed: str) -> str:
    cited, tested = layer["cited"], layer["tested"]
    sections = [
        f"# Layer {layer['number']}: {layer['name']}",
        "<!-- Generated from catalog/layers.yaml. Change that file, not this page. -->",
        f"Cited: {cited['status']}",
        f"Tested: {tested['status']}",
        f"Kind: {KINDS[layer['kind']]}",
        f"Last reviewed: {reviewed}",
        "## What it is",
        layer["description"],
        "## How a business adds it",
        layer["how_to_implement"],
        "## How to test it",
        layer["how_to_verify"],
        "## Cited",
        f"Cited: {cited['status']}",
        cited["evidence"],
        _sources(cited["sources"]),
        "## Tested",
        f"Tested: {tested['status']}",
        tested["evidence"],
        _sources(tested["sources"]),
        "## Official sources",
        _links(layer["official_sources"]),
    ]
    if layer.get("notes"):
        sections += ["## Notes", layer["notes"]]
    return "\n\n".join(sections) + "\n"


def write_pages(catalog: dict, root: str | Path = LAYERS_DIR) -> list[Path]:
    Path(root).mkdir(parents=True, exist_ok=True)
    paths = []
    for layer in catalog["layers"]:
        path = page_path(layer, root)
        path.write_text(render(layer, catalog["last_reviewed"]), encoding="utf-8")
        paths.append(path)
    return paths


def _sources(urls: list[str]) -> str:
    return _links(urls) if urls else "No source is linked."


def _links(urls: list[str]) -> str:
    return "\n".join(f"- <{url}>" for url in urls)


if __name__ == "__main__":
    for written in write_pages(load()):
        print(f"Wrote {written}")
