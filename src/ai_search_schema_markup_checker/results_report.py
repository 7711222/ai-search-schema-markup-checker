"""The `proof test` report: rates with ranges, the denominator, and where wrong facts came from."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from .runner import load_run
from .trace import own_site_first

API_NOTE = (
    "These results show what each company's API said. The answers people see in the ChatGPT, Claude "
    "or Perplexity apps can differ: the apps add their own instructions, memory and search settings."
)
ERROR_NOTE = (
    "Answers quoted as wrong are the AI tool's errors, not statements by the company. Each one is checked "
    "against the company's own fact file."
)


def write_report(folder: Path) -> Path:
    path = folder / "report.md"
    path.write_text(render(folder), encoding="utf-8")
    return path


def render(folder: Path) -> str:
    meta, answers, scores, traces = load_run(folder)
    facts = {f["id"]: f for f in meta["facts"]}
    questions = {q["id"]: q for q in meta["questions"]}
    configs = [f"{e['engine']} ({e['setting']})" for e in meta["engines"]]
    errored = [a for a in answers if a.error]
    out = [
        f"# What the AI tools say about {meta['company']}",
        "",
        f"Run started {meta['started_at']} with ai-search-schema-markup-checker {meta['tool_version']}. "
        f"Judge: {meta['judge_model'] or 'none (every fact needs a person)'}.",
        "",
        f"> {API_NOTE}",
        ">",
        f"> {ERROR_NOTE}",
        "",
        "## The denominator",
        "",
        f"{len(meta['questions'])} questions × {meta['repeats']} repeats × {len(configs)} engine settings "
        f"= **{len(answers)} answers**. {len(errored)} calls failed and are left out of every rate. "
        f"{len(scores)} fact checks were scored across the answers that came back.",
        "",
        "| Engine setting | Model asked for | Model that answered | Answers | Failed |",
        "|---|---|---|---|---|",
    ]
    for config in meta["engines"]:
        mine = [a for a in answers if a.engine == config["engine"] and a.setting == config["setting"]]
        returned = sorted({a.model_returned for a in mine if a.model_returned}) or ["(none)"]
        out.append(f"| {config['engine']} ({config['setting']}) | `{config['model_requested']}` | "
                   f"{', '.join(f'`{m}`' for m in returned)} | {len(mine)} | {sum(1 for a in mine if a.error)} |")

    out += ["", "## Fact by fact", "",
            "Rate = correct answers out of the decided checks for that fact (unsure checks wait for a person "
            "and aren't counted). Range = the lowest and highest rate across engine settings.", "",
            "| Fact | Correct | Wrong | Missing | Unsure | Rate | Range across engines |",
            "|---|---|---|---|---|---|---|"]
    by_fact: dict[str, list] = defaultdict(list)
    for s in scores:
        by_fact[s.fact_id].append(s)
    for fact_id, fact in facts.items():
        mine = by_fact.get(fact_id, [])
        if not mine:
            continue
        counts = Counter(s.label for s in mine)
        decided = len(mine) - counts["unsure"]
        rate = f"{counts['correct']} of {decided}" if decided else "needs a person"
        out.append(f"| {fact['label']} | {counts['correct']} | {counts['wrong']} | {counts['missing']} | "
                   f"{counts['unsure']} | {rate} | {_range(mine)} |")

    out += ["", "## By engine setting", "", "| Engine setting | Correct (of decided) | Wrong | Missing | Unsure |", "|---|---|---|---|---|"]
    for label in configs:
        mine = [s for s in scores if f"{s.engine} ({s.setting})" == label]
        counts = Counter(s.label for s in mine)
        decided = len(mine) - counts["unsure"]
        share = f" ({100 * counts['correct'] // decided}%)" if decided else ""
        out.append(f"| {label} | {counts['correct']} of {decided}{share} | "
                   f"{counts['wrong']} | {counts['missing']} | {counts['unsure']} |")

    out += ["", "## Where the wrong facts came from", ""]
    if not traces:
        out.append("No wrong facts were found.")
    else:
        sources = Counter(t.source for t in traces)
        out.append("Sources: " + ", ".join(f"{name}: {n}" for name, n in sources.most_common()) + ".")
        out.append("")
        groups: dict[tuple, list] = defaultdict(list)
        for t in own_site_first(traces):
            answer = answers[t.answer_index]
            groups[(t.fact_id, answer.config, t.wrong_claim, t.source, tuple(t.pages))].append(answer)
        for (fact_id, config, claim, source, pages), group in groups.items():
            fact = facts.get(fact_id, {}).get("label", fact_id)
            asked = sorted({questions[a.question_id]["text"] for a in group})
            line = (f"- **{fact}**, {config}, {len(group)} answer{'s' if len(group) != 1 else ''} "
                    f"(asked: {'; '.join(asked)}). The AI said: \"{claim or '(no exact words given)'}\". "
                    f"Source: **{source}**")
            if pages:
                line += " — " + ", ".join(f"[{_short(u)}]({u})" for u in pages)
            out.append(line + ".")

    unsure = [s for s in scores if s.label == "unsure"]
    out += ["", "## Needs a person", ""]
    if unsure:
        out.append(f"{len(unsure)} fact checks are marked unsure. Settle each one in scores.jsonl (set the label and "
                   "`judged_by` to `person`), then run `proof report` on this folder.")
    else:
        out.append("Nothing. Every fact check was decided.")

    out += ["", "## Every answer", "", "Cited sources are shown as links, as OpenAI and Anthropic require.", ""]
    for i, answer in enumerate(answers):
        out.append(f"### {i + 1}. {answer.config}, run {answer.repeat}: {answer.question}")
        out.append("")
        out.append(f"Model that answered: `{answer.model_returned or 'unknown'}`. Asked {answer.asked_at}.")
        out.append("")
        if answer.error:
            out.append(f"Failed: {answer.error}")
        else:
            out += ["> " + line if line else ">" for line in (answer.text or "(empty answer)").splitlines()]
            if answer.citations:
                out += ["", "Cited: " + ", ".join(f"[{c.title or _short(c.url)}]({c.url})" for c in answer.citations)]
        out.append("")
    return "\n".join(out) + "\n"


def _range(scores) -> str:
    per: dict[str, list] = defaultdict(list)
    for s in scores:
        per[f"{s.engine} ({s.setting})"].append(s)
    rates = [(sum(1 for s in v if s.label == "correct"), sum(1 for s in v if s.label != "unsure"))
             for v in per.values()]
    rates = sorted((r for r in rates if r[1]), key=lambda r: r[0] / r[1])
    if not rates:
        return ""
    low, high = rates[0], rates[-1]
    return f"{low[0]}/{low[1]} to {high[0]}/{high[1]}" if low != high else f"{low[0]}/{low[1]} everywhere"


def _short(url: str) -> str:
    return url.split("://", 1)[-1].split("/", 1)[0]
