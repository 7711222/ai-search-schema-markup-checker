"""The hard-case library: one readable page per case, written from catalog/cases.yaml.

Regenerate the pages from the repo root with: python3 -m ai_search_schema_markup_checker.cases
catalog/validate_cases.py checks the library itself; this module only reads it.
"""

from __future__ import annotations

from pathlib import Path

import yaml

CASES_FILE = Path("catalog/cases.yaml")
CASES_DIR = Path("cases")


def load(path: str | Path = CASES_FILE) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["cases"]


def page_path(case: dict, root: str | Path = CASES_DIR) -> Path:
    return Path(root) / f"{case['number']:02d}-{case['id']}" / "case.md"


def render(case: dict) -> str:
    tested = case["tested"]
    terms = [f"- `{use['type']}`: " + ", ".join(f"`{p}`" for p in use["properties"]) for use in case["uses"]]
    # In code formatting because Markdown would hide <business name> as an unknown HTML tag.
    template = f"`{case['sentence_template']}`" if case["sentence_template"] else "None for this case."
    sections = [
        f"# Case {case['number']}: {case['name']}",
        "<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->",
        f"Tested: {tested['status']}",
        "## The case", case["the_case"],
        "## The pattern", case["pattern"],
        "## schema.org terms it uses", "\n".join(terms) or "None for this case.",
        "## What the visible sentence says", case["visible_sentence_says"],
        "## Sentence template", template,
        "## What cannot be said", case["cannot_say"],
        "## Sources", _links(case["sources"]),
        "## Test evidence", tested["evidence"],
    ]
    if tested["sources"]:
        sections.append(_links(tested["sources"]))
    return "\n\n".join(sections) + "\n"


def write_pages(cases: list[dict], root: str | Path = CASES_DIR) -> list[Path]:
    paths = []
    for case in cases:
        path = page_path(case, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(case), encoding="utf-8")
        paths.append(path)
    return paths


def _links(urls: list[str]) -> str:
    return "\n".join(f"- <{url}>" for url in urls)


if __name__ == "__main__":
    for written in write_pages(load()):
        print(f"Wrote {written}")
