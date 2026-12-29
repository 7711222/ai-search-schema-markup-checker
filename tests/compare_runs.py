"""Builds made-up test runs through the real storage code. Run it to rebuild tests/fixtures/compare-change."""

from __future__ import annotations

import shutil
from pathlib import Path

from ai_search_schema_markup_checker import __version__, config
from ai_search_schema_markup_checker.compare import PHASES
from ai_search_schema_markup_checker.providers.base import Answer, Citation
from ai_search_schema_markup_checker.store import RunFolder

FIXTURE = Path(__file__).parent / "fixtures" / "compare-change"
MODELS = {name: f"{name}-example-2027-01-01" for name in ("openai", "anthropic", "perplexity")}
TIMES = {"baseline-1": "2027-01-04", "baseline-2": "2027-01-11", "after": "2027-01-20"}

# How many test answers cite the expected source and contain the expected facts, per phase.
# The rates match examples/sample-report.md, apart from Perplexity's failed call and two answers with no search.
FIXTURE_RUNS = {
    "openai": [dict(cite=4, fact=5), dict(cite=5, fact=6), dict(cite=12, fact=14)],
    "anthropic": [dict(cite=6, fact=7), dict(cite=5, fact=6), dict(cite=7, fact=8)],
    "perplexity": [dict(cite=8, fact=10), dict(cite=13, fact=12), dict(cite=15, fact=16, failed=1, unsearched=2)],
}


def make_phase(folder: Path, label: str, plan: config.PromptConfig, engines: dict[str, dict], models=MODELS) -> None:
    """Each engine takes: cite, fact, control (yes counts), failed, unsearched, control_failed, returned (model name)."""
    run = RunFolder(folder, label, plan, {n: models[n] for n in plan.providers}, {}, [], __version__)
    day = TIMES[label]
    for name in plan.providers:
        want = {"cite": 0, "fact": 0, "control": 8, "failed": 0, "unsearched": 0, "control_failed": 0,
                "returned": models[name], **engines[name]}
        for role in ("test", "control"):
            prompts = [p for p in plan.prompts if p.role == role]
            calls = [(p, r) for r in range(1, plan.runs_per_prompt + 1) for p in prompts]
            failed = want["failed"] if role == "test" else want["control_failed"]
            searched = len(calls) - failed - (want["unsearched"] if role == "test" else 0)
            cite, fact = (want["cite"], want["fact"]) if role == "test" else (want["control"], len(calls))
            for i, (p, r) in enumerate(calls):
                answer = Answer(name, "web", models[name], want["returned"], p.id, p.text, r, asked_at=f"{day}T17:30:00Z")
                if i >= len(calls) - failed:
                    answer.error, answer.model_returned = "RuntimeError: HTTP 503: made-up failure", ""
                else:
                    said = ", ".join(p.expected_facts) if i < fact else "nothing that was expected"
                    answer.text = f"Made-up answer: {said}."
                    answer.search_performed = i < searched
                    source = f"https://{p.expected_sources[0]}/" if i < cite else "https://trades-directory.example/listing"
                    answer.citations = [Citation(source)] if answer.search_performed else []
                run.add(p, answer)
    run.head.update(started_at=f"{day}T17:00:00Z")
    run.finish()
    run.head.update(finished_at=f"{day}T18:00:00Z")
    run._save()
    shutil.rmtree(run.path / "raw")
    (run.path / "results.csv").unlink()


def make_runs(folder: Path, engines: dict[str, list[dict]]) -> None:
    """All three phases, from the prompts.yaml already in `folder`."""
    plan = config.load(folder / "prompts.yaml")
    for i, label in enumerate(PHASES):
        make_phase(folder, label, plan, {name: phases[i] for name, phases in engines.items()})


if __name__ == "__main__":
    for phase in PHASES:
        shutil.rmtree(FIXTURE / phase, ignore_errors=True)
    make_runs(FIXTURE, FIXTURE_RUNS)
