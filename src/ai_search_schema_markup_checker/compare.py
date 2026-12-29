"""Compare the three phases of a test and apply the pass rule in PREREGISTRATION.md section 4, one engine at a time.

Everything is worked out from exact counts. Percentages are rounded only when they are shown.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from . import config
from .score import NO_DATA, summarize

PHASES = ("baseline-1", "baseline-2", "after")
NAMES = {"baseline-1": "Baseline 1", "baseline-2": "Baseline 2", "after": "After"}
THRESHOLD = Fraction(20, 100)
HALF = Fraction(10, 100)

CHANGE, NO_CHANGE = "change", "no change found"
NOT_SEEN, MODEL_CHANGED, INCONCLUSIVE = "change not seen", "model changed", "inconclusive"
# PREREGISTRATION.md doesn't say which result wins when several apply. The first one here that applies is used.
ORDER = (NO_DATA, NOT_SEEN, MODEL_CHANGED, INCONCLUSIVE, CHANGE, NO_CHANGE)

MEASURES = {  # name: (prompt role, score)
    "citation": ("test", "expected_citation"),
    "control": ("control", "expected_citation"),
    "fact": ("test", "expected_fact"),
    "mention": ("test", "mention"),
}
Counts = list  # one {"yes", "of"} per phase, or None where there is no data


class CompareError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Rule:
    text: str
    found: str
    met: bool


@dataclass
class EngineResult:
    name: str
    outcome: str
    why: list[str]
    rules: list[Rule]
    counts: dict[str, Counts]           # answers where a search ran
    memory_counts: dict[str, Counts]    # answers where no search ran
    no_search: list[int]
    failures: list[dict[str, int]]      # per phase: error message -> number of calls
    requested: list[list[str]]
    returned: list[list[str]]
    citation_rule: str


@dataclass
class Comparison:
    folder: Path
    phases: list[dict]                  # each phase's results.json without its answers
    engines: list[EngineResult]
    changed_at: str
    seen_evidence: str
    expected_sources: list[str]
    warnings: list[str] = field(default_factory=list)


def load(folder: Path) -> Comparison:
    """Read the three phases and judge every engine. Raises CompareError when they can't be compared."""
    if not folder.is_dir():
        raise CompareError([f"Folder not found: {folder}"])
    problems: list[str] = []
    phases = [_read(folder, label, problems) for label in PHASES]
    if problems:
        raise CompareError(problems)

    for key, name in (("config_hash", "test plan"), ("scoring_rules", "version of the scoring rules")):
        values = [p.get(key) for p in phases]
        if len({str(v) for v in values}) > 1:
            shown = ", ".join(f"{label} {str(v)[:12]}" for label, v in zip(PHASES, values))
            problems.append(f"The {name} isn't the same in all three runs ({shown}). Runs can only be compared when nothing "
                            "about the test changed. Start again in a new run folder.")
    plan = _plan(folder, phases[0]["config_hash"], problems)
    if problems:
        raise CompareError(problems)

    saved = phases[-1].get("change") or {}
    later = plan.change if plan else {}
    changed_at, evidence = (_text(later.get(k)) or _text(saved.get(k)) for k in config.FILLED_IN_LATER)
    warnings = _timeline(phases, changed_at, evidence, added_later=bool(evidence and not _text(saved.get("seen_evidence"))))
    try:
        engines = [judge(name, [p["results"] for p in phases], bool(evidence)) for name in phases[0]["models"]]
        sources = list(dict.fromkeys(s for r in phases[0]["results"] for s in r.get("expected_sources", [])))
    except (KeyError, TypeError, AttributeError, ValueError):
        raise CompareError(["A results.json file is damaged: some answers don't have the expected fields."]) from None
    heads = [{k: v for k, v in p.items() if k not in ("results", "summary")} for p in phases]
    return Comparison(folder, heads, engines, changed_at, evidence, sources, warnings)


def _read(folder: Path, label: str, problems: list[str]) -> dict:
    path = folder / label / "results.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        status, saved, planned = data["status"], len(data["results"]), data["planned_calls"]
        data["config_hash"], data["models"].keys()
    except (FileNotFoundError, NotADirectoryError):
        problems.append(f"The {label} run is missing: there is no {path}. Run `proof test` with --label {label} first.")
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        problems.append(f"The {label} run can't be read: {path} is damaged.")
        return {}
    if status != "complete" or saved != planned:
        problems.append(f"The {label} run is incomplete: {saved} of {planned} calls were saved. Rename its folder, then run "
                        f"`proof test` with --label {label} again.")
    return data


def _plan(folder: Path, config_hash: str, problems: list[str]) -> config.PromptConfig | None:
    """The run folder's own prompts.yaml, which may hold the change date and evidence filled in later."""
    path = folder / "prompts.yaml"
    if not path.exists():
        return None
    try:
        plan = config.load(path)
    except config.ConfigError as exc:
        problems.append(f"{path} needs fixing: {exc.problems[0]}")
        return None
    if plan.config_hash != config_hash and not problems:
        problems.append(f"{path} was edited after the runs, so it no longer matches them. Only changed_at and seen_evidence may "
                        "be filled in later. Undo the other edits, or start again in a new run folder.")
    return plan


def judge(name: str, rows: list[list[dict]], seen: bool) -> EngineResult:
    """Apply the pass rule to one engine. `rows` holds the saved answers of each phase, in order."""
    mine = [[r for r in phase if r["provider"] == name] for phase in rows]
    summaries = [summarize(phase, [name], len(phase))[name] for phase in mine]
    counts, memory = ({measure: [_count(s[group][role][score]) for s in summaries] for measure, (role, score) in MEASURES.items()}
                      for group in ("search_ran", "no_search_ran"))
    requested = [sorted({r["model_requested"] for r in phase}) for phase in mine]
    returned = [sorted({r["model_returned"] for r in phase if r["model_returned"] or r["scores"]["status"] == "ok"})
                for phase in mine]
    same_model = all(len({m for phase in names for m in phase}) <= 1 for names in (requested, returned))

    after = moved(counts["citation"])
    controls = moved(counts["control"])
    first, second = (rate(c) for c in counts["citation"][:2])
    spread = None if first is None or second is None else abs(first - second)
    rules = [
        Rule("After is at least 20 points from the baseline average", points(after, signed=True), after is not None and abs(after) >= THRESHOLD),
        Rule("The two baselines are less than 10 points apart", points(spread), spread is not None and spread < HALF),
        Rule("The control prompts moved less than 10 points", points(controls, signed=True), controls is not None and abs(controls) < HALF),
        Rule("There is evidence that the engines saw the change", "recorded" if seen else "none recorded", seen),
        Rule("The model was the same in all three phases", "same" if same_model else "different", same_model),
    ]

    unclear = []
    for measure, title in (("citation", "test"), ("control", "control")):
        gaps = [NAMES[label] for label, c in zip(PHASES, counts[measure]) if c is None]
        if gaps:
            unclear.append(f"There are no {title} answers to count in {' or '.join(gaps)}, because every call failed or no search ran.")
    if spread is not None and spread >= HALF:
        unclear.append(f"The two baselines are {points(spread)} apart. The rule needs less than 10.")
    if controls is not None and abs(controls) >= HALF:
        unclear.append(f"The control prompts moved {points(abs(controls))}. The rule needs less than 10.")
    if after is not None and HALF < abs(after) < THRESHOLD:
        unclear.append(f"After moved {points(abs(after))}: more than 10, but less than 20.")

    empty = [NAMES[label] for label, s in zip(PHASES, summaries) if s["status"] == NO_DATA]
    applies = {
        NO_DATA: bool(empty),
        NOT_SEEN: not seen,
        MODEL_CHANGED: not same_model,
        INCONCLUSIVE: bool(unclear),
        CHANGE: after is not None and abs(after) >= THRESHOLD,
        NO_CHANGE: after is not None and abs(after) <= HALF,
    }
    outcome = next(o for o in ORDER if applies[o])
    why = {
        NO_DATA: [f"There were no valid answers in {' or '.join(empty)}, so nothing can be said about this engine."],
        NOT_SEEN: ["No evidence was recorded that the engines saw the change. This says nothing about whether the change works."],
        MODEL_CHANGED: ["The model wasn't the same in all three phases, so a difference could come from the model. This counts as inconclusive."],
        INCONCLUSIVE: unclear,
    }.get(outcome)
    if outcome == CHANGE:
        why = [f"After is {points(abs(after))} {'higher' if after > 0 else 'lower'} than the baseline average, and the other four rules hold."]
    elif outcome == NO_CHANGE:
        why = [f"After is within 10 points of the baseline average ({points(after, signed=True)}), and rules 2 to 5 hold."]

    failures = []
    for phase in mine:
        errors: dict[str, int] = {}
        for r in phase:
            if r["scores"]["status"] == NO_DATA:
                message = " ".join((r["error"] or "empty answer").split())
                errors[message] = errors.get(message, 0) + 1
        failures.append(errors)
    return EngineResult(name, outcome, why, rules, counts, memory, [s["no_search_ran"]["answers"] for s in summaries], failures,
                        requested, returned, summaries[0]["citation_rule"])


def _count(value) -> dict | None:
    return None if value == NO_DATA else value


def rate(count: dict | None) -> Fraction | None:
    return Fraction(count["yes"], count["of"]) if count else None


def moved(counts: Counts) -> Fraction | None:
    """After minus the average of the two baseline rates."""
    first, second, after = (rate(c) for c in counts)
    return None if None in (first, second, after) else after - (first + second) / 2


def points(value: Fraction | None, signed: bool = False) -> str:
    """Percentage points for display. A value just short of 10 or 20 never shows as 10 or 20."""
    if value is None:
        return NO_DATA
    exact = value * 100
    for digits in range(1, 9):
        shown = round(exact, digits)
        if shown == exact or abs(shown) not in (10, 20):
            break
    text = f"{float(shown):{'+' if signed and shown else ''}.{digits}f}".rstrip("0").rstrip(".")
    return f"{text} {'point' if text.lstrip('+-') == '1' else 'points'}"


def _timeline(phases: list[dict], changed_at: str, evidence: str, added_later: bool) -> list[str]:
    """Departures from the three-phase timeline. The pass rule doesn't count them, so they are shown, not judged."""
    start = [_when(p.get("started_at")) for p in phases]
    end = [_when(p.get("finished_at")) for p in phases]
    change = _when(changed_at)
    warnings = []
    if _earlier(start[1], end[0]) or _earlier(start[2], end[1]):
        warnings.append("The runs weren't made in order: Baseline 1, Baseline 2, After.")
    elif start[0] and start[1] and (start[1].date() - start[0].date()).days < 7:
        warnings.append("Baseline 2 started less than 7 days after Baseline 1, so it may not show a normal week's drift.")
    if changed_at and not change:
        warnings.append(f"The change date \"{changed_at}\" isn't a date the tool can read. Use a form like 2027-01-12T09:00:00-08:00.")
    elif evidence and not changed_at:
        warnings.append("No change date was recorded, so the tool can't check that the change was made between Baseline 2 and After.")
    elif change:
        if _earlier(change, end[1]):
            warnings.append("The change is dated before Baseline 2 finished, so Baseline 2 may not be a true baseline.")
        if _earlier(start[2], change):
            warnings.append("The change is dated after the After run started, so the After run can't show its effect.")
        elif start[2] and (start[2].date() - change.date()).days > 21:
            warnings.append("The After run started more than 21 days after the change. Check that the evidence is from within those 21 days.")
    if added_later:
        warnings.append("The evidence that the engines saw the change was written down after the After run, not before it.")
    return warnings


def _when(value) -> datetime | None:
    try:
        return datetime.fromisoformat(_text(value))
    except ValueError:
        return None


def _earlier(a: datetime | None, b: datetime | None) -> bool:
    if a is None or b is None:
        return False
    if a.tzinfo and b.tzinfo:
        return a.astimezone(timezone.utc) < b.astimezone(timezone.utc)
    return a.date() < b.date()  # a date without a time or time zone can only be compared by day


def _text(value) -> str:
    return "" if value is None else " ".join(str(value).split())
