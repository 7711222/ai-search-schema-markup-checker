"""The site-wide schema plan. Plain code: no AI and no network.

`proof bible` and `proof plan` are the same command.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from . import csv_reader
from .csv_reader import ListError
from .facts import FactError, PlanFacts, load_plan
from .safety import SafeLoader
from .vocab import bundled_path

RULES = (
    ("similar-names", "A not_to_be_confused_with entry means similar-names."),
    ("person-and-company", "A person and an organization in one fact file means person-and-company."),
    ("several-locations", "More than one location means several-locations."),
)


class PlanError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def write_plan(urls: str, facts_path: str, out: str, page_types: Path | None = None) -> tuple[int, int, list[str], int]:
    """Write the plan. Returns pages, entities, hard-case ids, and the number of open questions."""
    folder = Path(out)
    if (folder / "schema-plan.yaml").exists() or (folder / "schema-plan.md").exists():
        raise PlanError([f"{folder} already holds a plan. Earlier plans are never overwritten. Choose another folder."])
    try:
        rows = csv_reader.read_pages(urls, required=csv_reader.COLUMNS)
        facts = load_plan(facts_path)
    except (ListError, FactError) as exc:
        raise PlanError(exc.problems if isinstance(exc, FactError) else [str(exc)]) from exc
    urls_seen = [row.url for row in rows]
    for url in dict.fromkeys(urls_seen):
        if urls_seen.count(url) > 1:
            raise PlanError([f'The page list repeats "{url}". Each page is listed once.'])
    types = _page_types(page_types or bundled_path("page-types.yaml"))
    cases = _hard_cases(facts)
    questions = _questions(rows, facts, types)
    pages = [_page(row, facts, types) for row in rows]
    data = {
        "site": facts.site,
        "pages": pages,
        "entities": [_entity_row(e) for e in facts.entities],
        "hard_cases": [{"id": case, "rule": rule, "decision": ""} for case, rule in cases],
        "left_out": _left_out(facts),
        "open_questions": questions,
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "schema-plan.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    (folder / "schema-plan.md").write_text(_markdown(facts, pages, types, cases, data["left_out"], questions), encoding="utf-8")
    return len(rows), len(facts.entities), [case for case, _ in cases], len(questions)


def _page_types(path: Path) -> dict[str, dict]:
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=SafeLoader)
    return {row["page_type"]: row for row in data["page_types"]}


def _hard_cases(facts: PlanFacts) -> list[tuple[str, str]]:
    org = facts.of("organization")
    found = []
    if org and org[0].fields.get("not_to_be_confused_with"):
        found.append(RULES[0])
    if facts.of("person") and org:
        found.append(RULES[1])
    if len(facts.of("location")) > 1:
        found.append(RULES[2])
    return found


def _questions(rows, facts: PlanFacts, types: dict) -> list[str]:
    questions = []
    for row in rows:
        if row.page_type not in types:
            questions.append(f'The page {row.url} has page type "{row.page_type}", which is not in catalog/page-types.yaml.')
            continue
        main = types[row.page_type].get("main_entity")
        if main and main != "none" and not _entity_for(row.url, main, facts):
            questions.append(f"The page {row.url} has no entity in the fact file.")
    for entity in facts.entities:
        if not entity.home_url:
            questions.append(f"{entity.name} has no home URL.")
        for field in entity.unsure:
            questions.append(f"{entity.name}: {field} is listed under unsure.")
        if entity.status == "unsure":
            questions.append(f"{entity.name} is marked unsure.")
    return questions


def _entity_for(url: str, kind: str, facts: PlanFacts):
    exact = [e for e in facts.entities if _path(e.home_url) == _path(url)]
    if exact:
        return exact[0]
    group = facts.of(kind)
    return group[0] if len(group) == 1 or kind == "organization" else None


def _page(row, facts: PlanFacts, types: dict) -> dict:
    spec = types.get(row.page_type) or {}
    main = spec.get("main_entity") or ""
    entity = _entity_for(row.url, main, facts) if main and main != "none" else None
    return {
        "url": row.url,
        "parent_url": row.parent_url,
        "page_type": row.page_type,
        "keyword": row.keyword,
        "schema_types": list(spec.get("use") or []),
        "entity": entity.id if entity else "",
    }


def _entity_row(entity) -> dict:
    names = [entity.name]
    for key in ("legal_name",):
        if entity.fields.get(key):
            names.append(str(entity.fields[key]))
    names += [str(n) for n in entity.fields.get("alternate_names") or []]
    return {"id": entity.id, "kind": entity.kind, "name": entity.name, "home_url": entity.home_url,
            "names": names, "status": entity.status, "unsure": entity.unsure}


def _left_out(facts: PlanFacts) -> list[dict]:
    if any(e.fields.get("ratings") or e.fields.get("reviews") for e in facts.entities):
        return []
    reason = "The fact file holds no ratings."
    return [{"type": "AggregateRating", "reason": reason}, {"type": "Review", "reason": reason}]


def _path(url: str) -> str:
    if "://" in url:
        url = "/" + url.split("://", 1)[1].split("/", 1)[-1] if "/" in url.split("://", 1)[1] else "/"
    return url or "/"


def _markdown(facts, pages, types, cases, left_out, questions) -> str:
    lines = [f"# Site-wide schema plan: {facts.site}", "",
             "The owner keeps this plan. It was written by plain code, with no AI and no network.", "",
             "## Entity map", "",
             "| Entity | Type | @id | Home URL |", "|---|---|---|---|"]
    for e in facts.entities:
        lines.append(f"| {e.name} | {e.kind} | `{e.id}` | {e.home_url or 'none'} |")
    lines += ["", "## Names", "", "| Entity | Exact spelling used everywhere |", "|---|---|"]
    for e in facts.entities:
        lines.append(f"| {e.name} | {e.name} |")
    lines += ["", "## Page-type matrix", "", "| Page type | Schema types used | Main entity |", "|---|---|---|"]
    for name, spec in types.items():
        lines.append(f"| {name} | {', '.join(spec.get('use') or [])} | {spec.get('main_entity')} |")
    lines += ["", "## Hard cases found", "", "| Case | Rule that found it | Decision |", "|---|---|---|"]
    if cases:
        for case, rule in cases:
            lines.append(f"| {case} | {rule} | |")
    else:
        lines.append("| none | | |")
    lines += ["", "## Links between entities", "", "| Page | Points to @id |", "|---|---|"]
    for page in pages:
        lines.append(f"| {page['url']} | {page['entity'] or 'none'} |")
    lines += ["", "## Left out on purpose", "", "| Type | Reason |", "|---|---|"]
    for item in left_out:
        lines.append(f"| {item['type']} | {item['reason']} |")
    lines += ["", "## Open questions for the owner", ""]
    lines += [f"- {q}" for q in questions] or ["- None."]
    lines.append("")
    return "\n".join(lines)
