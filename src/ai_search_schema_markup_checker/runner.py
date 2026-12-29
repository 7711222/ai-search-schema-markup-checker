"""One `proof test` run: ask, store, score, trace. Everything is kept as plain JSON files.

A run folder holds:
  run.json        what was asked, of which engines, when, with which tool version
  answers.jsonl   every raw answer with model, date, web-search setting and cited URLs
  scores.jsonl    one line per fact per answer: correct, wrong, missing or unsure
  traces.jsonl    where each wrong fact came from
  report.md       the readable report (rebuild it any time with `proof report <folder>`)

To settle an "unsure" by hand, change its label in scores.jsonl and set judged_by to "person",
then run `proof report <folder>`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator

from . import __version__
from .config import PromptConfig
from .engines import Answer, Citation, Setup, ask, setups
from .facts import Facts
from .questions import Fact, Question, facts_to_score, questions_for
from .scoring import Score, score_answer
from .settings import Engine
from .store import RunFolder
from .trace import Trace, trace


def plan(facts: Facts, active_engines, repeats: int):
    scored = facts_to_score(facts)
    questions = questions_for(facts, scored, facts.questions)
    configs = setups(active_engines)
    calls = len(questions) * repeats * len(configs)
    return scored, questions, configs, calls


def estimate_text(questions: list[Question], configs: list[Setup], repeats: int, judged: bool) -> str:
    calls = len(questions) * repeats * len(configs)
    lines = [
        f"This run asks {len(questions)} questions × {repeats} repeats × {len(configs)} engine settings "
        f"= {calls} API calls.",
        f"Engine settings: {', '.join(c.label for c in configs) or 'none'}.",
    ]
    if judged:
        lines.append(f"Scoring adds up to {calls} judge calls on Anthropic.")
    else:
        lines.append("No judge is available, so every fact will be marked unsure for a person to score.")
    lines.append("Each call is billed by its provider at that provider's rates.")
    return "\n".join(lines)


def ask_each(configs: list[Setup], questions: list, repeats: int, http=None, anthropic_client=None,
             progress: Callable[[str], None] = lambda _: None) -> Iterator[Answer]:
    """Every question, to every engine setting, `repeats` times. Each one is a fresh request with no history."""
    total = len(questions) * repeats * len(configs)
    done = 0
    for config in configs:
        for question in questions:
            for repeat in range(1, repeats + 1):
                done += 1
                progress(f"[{done}/{total}] {config.label}: {question.text} (run {repeat})")
                yield ask(config, question.id, question.text, repeat, http=http,
                          anthropic_client=anthropic_client if config.engine.name == "anthropic" else None)


def ask_prompts(config: PromptConfig, engines: dict[str, Engine], http=None, anthropic_client=None,
                progress: Callable[[str], None] = lambda _: None) -> Iterator[Answer]:
    """Ask a `prompts.yaml` plan: web search on for every call, and no backup model, so the pinned one answers."""
    web = [Setup(engines[name], True, fallback=False) for name in config.providers]
    return ask_each(web, config.prompts, config.runs_per_prompt, http, anthropic_client, progress)


def run_prompts(config: PromptConfig, engines: dict[str, Engine], root: Path, label: str, cost: dict, secrets: list[str],
                http=None, anthropic_client=None, progress: Callable[[str], None] = lambda _: None) -> tuple[RunFolder, str]:
    """Ask, score and save a whole plan. Returns the run and, if it stopped early, the reason."""
    models = {name: engines[name].model for name in config.providers}
    folder = RunFolder(root, label, config, models, cost, secrets, __version__)
    prompts = {p.id: p for p in config.prompts}
    try:
        for answer in ask_prompts(config, engines, http, anthropic_client, progress):
            folder.add(prompts[answer.question_id], answer)
        folder.finish()
    except KeyboardInterrupt:
        return folder, "it was stopped"
    except OSError as exc:  # for example, a full disk
        return folder, f"a file couldn't be saved ({exc.strerror})"
    return folder, ""


def run(facts: Facts, facts_path: str, configs: list[Setup], questions: list[Question], scored: list[Fact],
        repeats: int, out_dir: Path, fetcher, judge_client=None, judge_model: str = "",
        http=None, anthropic_client=None, progress: Callable[[str], None] = lambda _: None) -> Path:
    started = datetime.now(timezone.utc)
    folder = out_dir / started.strftime("%Y-%m-%dT%H%M%SZ")
    folder.mkdir(parents=True, exist_ok=False)
    meta = {
        "tool_version": __version__,
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "company": facts.name,
        "company_url": facts.url,
        "facts_file": facts_path,
        "facts_sha256": hashlib.sha256(Path(facts_path).read_bytes()).hexdigest() if Path(facts_path).exists() else "",
        "repeats": repeats,
        "engines": [{"engine": c.engine.name, "setting": c.setting, "model_requested": c.engine.model} for c in configs],
        "judge_model": judge_model if judge_client else "",
        "questions": [asdict(q) for q in questions],
        "facts": [asdict(f) for f in scored],
    }
    _write_json(folder / "run.json", meta)

    by_id = {f.id: f for f in scored}
    answers: list[Answer] = []
    with open(folder / "answers.jsonl", "w", encoding="utf-8") as out:
        for answer in ask_each(configs, questions, repeats, http, anthropic_client, progress):
            answers.append(answer)
            out.write(json.dumps(asdict(answer), ensure_ascii=False) + "\n")
            out.flush()

    q_by_id = {q.id: q for q in questions}
    scores: list[Score] = []
    with open(folder / "scores.jsonl", "w", encoding="utf-8") as out:
        for i, answer in enumerate(answers):
            question = q_by_id[answer.question_id]
            facts_for_q = [by_id[f] for f in question.fact_ids if f in by_id]
            for score in score_answer(i, facts.name, question, answer, facts_for_q, judge_client, judge_model):
                scores.append(score)
                out.write(json.dumps(asdict(score), ensure_ascii=False) + "\n")

    with open(folder / "traces.jsonl", "w", encoding="utf-8") as out:
        for score in scores:
            if score.label == "wrong":
                t = trace(score.answer_index, score.fact_id, score.wrong_claim, answers[score.answer_index],
                          facts.url, fetcher)
                out.write(json.dumps(asdict(t), ensure_ascii=False) + "\n")

    from .results_report import write_report
    write_report(folder)
    return folder


def load_run(folder: Path):
    meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    answers = []
    for line in _lines(folder / "answers.jsonl"):
        data = json.loads(line)
        data["citations"] = [Citation(**c) for c in data.get("citations", [])]
        data["sources"] = [Citation(**c) for c in data.get("sources", [])]
        answers.append(Answer(**data))
    scores = [Score(**json.loads(line)) for line in _lines(folder / "scores.jsonl")]
    traces = [Trace(**json.loads(line)) for line in _lines(folder / "traces.jsonl")]
    return meta, answers, scores, traces


def _lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
