"""Turn a result into text, JSON or Markdown."""

from __future__ import annotations

import json
import textwrap
from dataclasses import asdict

from .model import DIFFERENT, HAND, LEVEL_NAMES, MAX_LEVEL, MISSING, SAME, Result

MARK = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "info": "INFO", "hand": "LOOK", "skip": "SKIP"}
PROMISE = "This score counts checkable errors. It does not predict citations, rankings, or traffic."
HOW = ("This tool reads the page's raw HTML, without running JavaScript, the way most AI crawlers do. It uses no AI and needs no key. "
       "\"Labels\" means JSON-LD: facts in the page's code that machines read and people don't see.")
CANT_SEE = ("What this check can't see: whether the facts are true, whether your host blocks AI crawlers, words inside pictures, "
            "text hidden by a style sheet, and any page other than this one.")
MANY_FACTS = 12


def level_line(result: Result) -> str:
    reached = result.level_reached()
    if not result.level_known:
        skipped = sum(bool(c.skipped) for c in result.checks if c.level == reached + 1)
        line = f"Level: can't be worked out, because {_count(skipped, 'L%d check' % (reached + 1))} had to be skipped."
        failed = sorted({c.level for c in result.checks if c.level is not None and c.errors})
        return line + (f" The checks that did run found errors at {' and '.join(f'L{n}' for n in failed)}." if failed else "")
    if reached < 0:
        return f"Level: none yet. Level 0 ({LEVEL_NAMES[0]}) isn't met."
    line = f"Level: L{reached} {LEVEL_NAMES[reached]}"
    if reached < MAX_LEVEL:
        line += f". Next: L{reached + 1} {LEVEL_NAMES[reached + 1]}"
    return line


def _counts(result: Result) -> list[str]:
    out = [_count(result.error_count, "error"), _count(result.warning_count, "warning")]
    if result.hand_count:
        out.append(f"{result.hand_count} to check by hand")
    skipped = sum(bool(c.skipped) for c in result.checks if c.level is not None)
    return out + ([f"{_count(skipped, 'check')} skipped"] if skipped else [])


def to_text(result: Result, verbose: bool = False) -> str:
    lines = [
        f"AI Search Schema Markup Checker check: {result.url}",
        PROMISE,
        "",
        *textwrap.wrap(HOW, 110),
        f"Checked {result.checked_at} with ai-search-schema-markup-checker {result.tool_version}, schema.org {result.vocab_version}",
        *(line for note in result.notes for line in textwrap.wrap(f"Note: {note}", 110)),
        "",
        level_line(result),
        ", ".join(_counts(result)),
    ]
    current = None
    for check in sorted(result.checks, key=lambda c: c.level is None):
        if check.level != current and check.level is not None:
            current = check.level
            lines += ["", f"L{current} {LEVEL_NAMES[current]}"]
        elif check.level is None:
            current = None
            lines += ["", "Doesn't count"]
        score = f"{check.score:>2}/10" if check.score is not None else "     "
        lines.append(f"  {MARK[check.status]}  {score}  {check.title}")
        if check.skipped:
            lines.append(f"              Skipped: {check.skipped}")
            continue
        if check.summary:
            lines.append(f"              {check.summary}")
        lines += _side_by_side(check, verbose)
        for finding in check.findings:
            if finding.severity == "info" and not verbose:
                continue
            lines.append(f"              - {finding.severity}: {finding.message}")
        if check.not_checked:
            lines.append(f"              Not checked: {check.not_checked}")
        if check.status in ("fail", "warn"):
            lines.append(f"              Why: {check.why}")
            if check.fix:
                lines.append(f"              What to do: {check.fix}")
            lines.append(f"              Source: {check.sources[0]}")
    lines += ["", *textwrap.wrap(CANT_SEE, 110)]
    return "\n".join(lines)


def _rows(check, verbose: bool) -> tuple[list, int]:
    """Problems first. A long list of matches is left out unless it's asked for."""
    rows = sorted(check.facts, key=lambda f: (DIFFERENT, MISSING, HAND, SAME).index(f.result))
    if verbose or len(rows) <= MANY_FACTS:
        return rows, 0
    kept = [f for f in rows if f.result != SAME]
    return kept, len(rows) - len(kept)


def _side_by_side(check, verbose: bool) -> list[str]:
    if not check.facts:
        return []
    rows, hidden = _rows(check, verbose)
    table = [("Fact", "In the labels", "On the visible page", "Result")] + [(f.name, f.labels, f.page, f.result) for f in rows]
    widths = [min(limit, max(len(r[i]) for r in table)) for i, limit in enumerate((30, 32, 32, 13))]
    out = []
    for n, row in enumerate(table):
        cells = [textwrap.wrap(cell, width) or [""] for cell, width in zip(row, widths)]
        for i in range(max(map(len, cells))):
            out.append(" " * 14 + "  ".join((c[i] if i < len(c) else "").ljust(w) for c, w in zip(cells, widths)).rstrip())
        if n == 0:
            out.append(" " * 14 + "  ".join("-" * w for w in widths))
    if hidden:
        out.append(" " * 14 + f"{hidden} more facts match. Add --verbose to list them.")
    return out


def to_json(result: Result) -> str:
    data = {"promise": PROMISE, **asdict(result)}
    del data["companies"]  # only used to compare pages, in the summary of a list
    known = result.level_known
    data["level_known"] = known
    data["level"] = result.level_reached() if known else None
    data["level_name"] = LEVEL_NAMES.get(result.level_reached(), "none") if known else "unknown"
    data["errors"] = result.error_count
    data["warnings"] = result.warning_count
    data["by_hand"] = result.hand_count
    for check, raw in zip(result.checks, data["checks"]):
        raw["status"] = check.status
        raw["score"] = check.score
    data["note"] = CANT_SEE
    return json.dumps(data, indent=2, ensure_ascii=False)


def to_markdown(result: Result) -> str:
    lines = [
        f"# AI Search Schema Markup Checker check: {result.url}",
        "",
        f"**{PROMISE}**",
        "",
        HOW,
        "",
        f"Checked {result.checked_at} with ai-search-schema-markup-checker {result.tool_version}, schema.org {result.vocab_version}.",
        "",
        *(line for note in result.notes for line in (f"Note: {note}", "")),
        f"**{level_line(result)}** · " + " · ".join(_counts(result)),
        "",
        "| Level | Check | Result | Score |",
        "|---|---|---|---|",
    ]
    for check in result.checks:
        if check.level is None:
            continue
        score = f"{check.score}/10" if check.score is not None else ""
        lines.append(f"| L{check.level} | {check.title} | {MARK[check.status]} | {score} |")
    for check in result.checks:
        problems = [f for f in check.findings if f.severity != "info"]
        if not (problems or check.facts or check.skipped or check.not_checked) or check.level is None:
            continue
        lines += ["", f"## {check.title}", ""]
        if check.skipped:
            lines.append(f"Skipped: {check.skipped}")
            continue
        lines += [check.why, ""]
        if check.facts:
            rows, hidden = _rows(check, verbose=False)
            lines += ["| Fact | In the labels | On the visible page | Result |", "|---|---|---|---|"]
            lines += ["| " + " | ".join(_cell(c) for c in (f.name, f.labels, f.page, f.result)) + " |" for f in rows]
            lines += [""] + ([f"{hidden} more facts match.", ""] if hidden else [])
        lines += [f"- **{f.severity}:** {f.message}" for f in problems]
        if check.not_checked:
            lines.append(f"- Not checked: {check.not_checked}")
        if check.fix and check.status in ("fail", "warn"):
            lines += ["", f"What to do: {check.fix}"]
        lines += ["", "Sources: " + ", ".join(f"<{s}>" for s in check.sources)]
    lines += ["", f"_{CANT_SEE}_", ""]
    return "\n".join(lines)


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


ENGINE_NAMES = {"openai": "OpenAI", "anthropic": "Anthropic (Claude)", "perplexity": "Perplexity"}
MEASURE_NAMES = {
    "citation": "**Expected citation, test prompts (decides the result)**",
    "control": "Expected citation, control prompts (rule 3)",
    "fact": "Expected fact, test prompts (shown only)",
    "mention": "Mention, unnamed prompts (shown only)",
}
API_VS_APP = "These results show what the APIs answer. A person using the apps may see something different."


def comparison_to_markdown(c) -> str:
    """The `proof compare` report. Each engine has its own section, so no two engines' rates share a table."""
    from .compare import NAMES, PHASES

    first, _, after = c.phases
    names = [NAMES[p] for p in PHASES]
    lines = ["# Before and after comparison", ""]
    if first.get("case_id"):
        lines.append(f"- **Case:** `{first['case_id']}`")
    if c.expected_sources:
        lines.append("- **Expected sources:** " + ", ".join(f"`{s}`" for s in c.expected_sources))
    lines += [
        f"- **Change tested:** {_line((after.get('change') or {}).get('description')) or 'not described'}",
        f"- **Protocol:** `PREREGISTRATION.md`, {first.get('runs_per_prompt')} runs per prompt, web search on for every call",
        "", f"> {API_VS_APP}", "",
        "## Results", "",
        "One result per engine, in the order of the test plan. This is not a ranking.", "",
        "| Engine | Result |", "|---|---|",
        *[f"| {ENGINE_NAMES.get(e.name, e.name)} | **{e.outcome}** |" for e in c.engines],
    ]
    if c.warnings:
        lines += ["", "**Check before relying on these results.** The pass rule doesn't count these points, but they matter:", "",
                  *[f"- {_line(w)}" for w in c.warnings]]
    for engine in c.engines:
        lines += _engine_section(engine, names)
    lines += [
        "", "## Run details", "",
        *[f"- **{name}:** {_time(p.get('started_at'))} to {_time(p.get('finished_at'))}, {p.get('saved_calls')} calls"
          for name, p in zip(names, c.phases)],
        f"- **Change made:** {_line(c.changed_at) or 'no date recorded'}",
        f"- **Evidence that the engines saw it:** {_line(c.seen_evidence) or 'none recorded'}",
        f"- **Test plan fingerprint:** `{first['config_hash']}`, the same in all three runs",
        "", "## How to read this", "",
        "- **x of n:** n is the number of answers where the API reported a search. Failed calls and answers without a search are "
        "left out of it and listed for each engine.",
        "- **Points** are percentage points. Each result is worked out from the exact counts, not the rounded percentages.",
        "- **Baseline average** is the average of the two baseline rates.",
        "- **When several results apply,** the first of these is used: `no data`, `change not seen`, `model changed`, "
        "`inconclusive`, then `change` or `no change found`. The rules table for each engine still shows every rule that failed.",
        "- **Exactly 10 points** from the baseline average counts as `no change found`. Exactly 20 counts as `change`.",
        "- **`change` can mean up or down.** It says the rate moved by more than the rule allows for drift. It doesn't prove why.",
        "- **The evidence is the owner's own note.** The tool records it but can't check it.",
        "", "## Limitations", "",
        "- **One site is one case study.** No single-site result changes any layer's `tested` rating in `catalog/layers.yaml`.",
        "- **Engines can't be compared with each other.** They count citations differently, as each section says.",
        "- These counts don't predict rankings, traffic or revenue.",
        "- Scoring matches text and links only. It doesn't check whether an answer is accurate; that takes a person.",
        "", f"**{API_VS_APP}**", "",
        f"Generated by AI Search Schema Markup Checker {after.get('tool_version', '')} (John Strozier). Produced with the help of AI tools.", "",
    ]
    return "\n".join(lines)


def _engine_section(e, names: list[str]) -> list[str]:
    head = "| " + " | ".join(["Measure", *names, "After vs. baseline average"]) + " |"
    lines = ["", f"## {ENGINE_NAMES.get(e.name, e.name)}: {e.outcome}", "", *[f"- {w}" for w in e.why], "",
             head, "|---|---|---|---|---|", *_measure_rows(e.counts, always=("citation", "control")), "",
             "| Rule | Found | Met? |", "|---|---|---|",
             *[f"| {i}. {r.text} | {r.found} | {'yes' if r.met else 'no'} |" for i, r in enumerate(e.rules, 1)], "",
             f"- **How this engine's citations are counted:** {e.citation_rule}.",
             f"- **Model asked for:** {_models(e.requested, names)}",
             f"- **Model the API reported:** {_models(e.returned, names)}",
             f"- **Failed or empty calls, left out:** {_per_phase([sum(f.values()) for f in e.failures], names)}"]
    for name, errors in zip(names, e.failures):
        lines += [f"  - {name}, {_count(n, 'call')}: {_line(message[:200])}" for message, n in errors.items()]
    lines.append(f"- **Answers where no search ran, left out:** {_per_phase(e.no_search, names)}")
    if any(e.no_search):
        lines += ["", "These answers came from the model's memory. They don't affect the result:", "",
                  head, "|---|---|---|---|---|",
                  *[row.replace(" (decides the result)", "").replace(" (rule 3)", "").replace("**", "")
                    for row in _measure_rows(e.memory_counts)]]
    return lines


def _measure_rows(counts: dict, always: tuple = ()) -> list[str]:
    from .compare import moved, points

    return [f"| {title} | {' | '.join(_x_of_n(c) for c in counts[key])} | {points(moved(counts[key]), signed=True)} |"
            for key, title in MEASURE_NAMES.items() if any(counts[key]) or key in always]


def _x_of_n(count: dict | None) -> str:
    if not count:
        return "no data"
    return f"{count['yes']} of {count['of']} ({100 * count['yes'] / count['of']:.1f}".removesuffix(".0") + "%)"


def _models(phases: list[list[str]], names: list[str]) -> str:
    shown = [", ".join(f"`{m}`" if m else "not reported" for m in phase) or "no data" for phase in phases]
    return f"{shown[0]} in all three phases" if len(set(shown)) == 1 else "; ".join(f"{n}: {s}" for n, s in zip(names, shown))


def _per_phase(values: list[int], names: list[str]) -> str:
    return ", ".join(f"{value} in {name}" for name, value in zip(names, values)) if any(values) else "none"


def _time(value) -> str:
    return str(value or "unknown").replace("T", " ").replace("Z", " UTC")


def _line(value) -> str:
    """One line of someone else's text, which can't add its own headings, tables or HTML to the report."""
    text = " ".join(str(value or "").split())
    return text.replace("&", "&amp;").replace("<", "&lt;").replace("|", "\\|")
