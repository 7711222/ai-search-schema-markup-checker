"""Save a `prompts.yaml` run as it happens, without ever overwriting an earlier one.

<run folder>/<label>/
  results.json   the plan's fingerprint, models, counts and every scored answer
  results.csv    one line per call, for a spreadsheet
  raw/           each API reply as it came back, one file per call

Both results files are rewritten after every answer and say "incomplete" until the last one is in, so a run
that is stopped, or a computer that shuts down, can't leave a file that looks finished.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import Prompt, PromptConfig
from .providers.base import Answer
from .score import CITATION_NOTE, CITATION_RULES, NO_DATA, SCORING_RULES, score, summarize

COLUMNS = ["label", "run_status", "provider", "model_requested", "model_returned", "prompt_id", "role", "kind", "run",
           "timestamp", "status", "search_ran", "expected_citation", "expected_fact", "facts_found", "mention",
           "citation_rule", "cited_urls", "accuracy", "judged_by", "error", "prompt", "answer"]


class RunFolder:
    def __init__(self, root: Path, label: str, plan: PromptConfig, models: dict[str, str], cost: dict,
                 secrets: list[str], tool_version: str) -> None:
        self.path = root / label
        self.secrets = [s for s in secrets if s]
        self.providers = plan.providers
        self.planned_each = plan.planned_calls // len(plan.providers)
        self.rows: list[dict] = []
        self.head = {
            "protocol_version": plan.protocol_version, "tool_version": tool_version, "case_id": plan.case_id,
            "label": label, "status": "incomplete", "started_at": _now(), "finished_at": None,
            "config_hash": plan.config_hash, "scoring_rules": SCORING_RULES, "change": plan.change, "models": models,
            "web_search": "on", "ai_judge": False, "claude_fallback_model": False,
            "runs_per_prompt": plan.runs_per_prompt, "planned_calls": plan.planned_calls, "saved_calls": 0,
            "citation_note": CITATION_NOTE, "cost_estimate": cost,
        }
        self.path.mkdir(parents=True, exist_ok=False)
        (self.path / "raw").mkdir()
        self._save()

    @property
    def complete(self) -> bool:
        return self.head["status"] == "complete"

    def add(self, prompt: Prompt, answer: Answer) -> None:
        name = f"{answer.engine}-{prompt.id}-{answer.repeat}.json"
        self._write(self.path / "raw" / name, _json(self._clean({
            "provider": answer.engine, "prompt_id": prompt.id, "run": answer.repeat, "asked_at": answer.asked_at,
            "model_requested": answer.model_requested, "error": answer.error, "replies": answer.raw or []})))
        self.rows.append(self._clean({
            "provider": answer.engine, "model_requested": answer.model_requested, "model_returned": answer.model_returned,
            "prompt_id": prompt.id, "prompt_role": prompt.role, "prompt_kind": prompt.kind, "prompt": prompt.text,
            "expected_sources": prompt.expected_sources,
            "run": answer.repeat, "timestamp": answer.asked_at, "web_search_enabled": True,
            "answer": answer.text, "citation_rule": CITATION_RULES[answer.engine],
            "citations": [{"url": c.url, "title": c.title} for c in answer.citations],
            "uncited_sources": [{"url": c.url, "title": c.title} for c in answer.sources],
            "scores": score(prompt, answer), "accuracy": "", "judged_by": "human", "error": answer.error,
        }))
        self.head["saved_calls"] = len(self.rows)
        self._save()

    def finish(self) -> None:
        self.head.update(status="complete", finished_at=_now())
        self._save()

    def summary(self) -> dict:
        return summarize(self.rows, self.providers, self.planned_each)

    def _save(self) -> None:
        self._write(self.path / "results.csv", self._csv())
        self._write(self.path / "results.json", _json({**self._clean(self.head), "summary": self.summary(), "results": self.rows}))

    def _csv(self) -> str:
        out = io.StringIO()
        writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
        writer.writeheader()
        for r in self.rows:
            s = r["scores"]
            missing = s["status"] == NO_DATA
            shown = {k: NO_DATA if missing else _yes_no(s[k]) for k in ("search_ran", "expected_citation", "expected_fact")}
            writer.writerow({k: _cell(v) for k, v in {
                **{k: r[k] for k in ("provider", "model_requested", "model_returned", "prompt_id", "run", "timestamp",
                                     "citation_rule", "accuracy", "judged_by", "error", "prompt", "answer")},
                "label": self.head["label"], "run_status": self.head["status"],
                "role": r["prompt_role"], "kind": r["prompt_kind"], "status": s["status"], **shown,
                "facts_found": NO_DATA if missing else f"{sum(f['found'] for f in s['facts'])} of {len(s['facts'])}",
                "mention": "" if r["prompt_kind"] == "named" else NO_DATA if missing else _yes_no(s["mention"]),
                "cited_urls": " ".join(c["url"] for c in r["citations"]),
            }.items()})
        return out.getvalue()

    def _clean(self, value):
        """The same data with every API key removed, wherever it turns up."""
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, "[key removed]")
            return value
        if isinstance(value, dict):
            return {self._clean(k): self._clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._clean(v) for v in value]
        return value

    @staticmethod
    def _write(path: Path, text: str) -> None:
        """Write beside the file, then swap it in, so a crash can't leave half a file."""
        part = path.with_name(path.name + ".part")
        # Excel needs the marker utf-8-sig adds to show dashes and accents correctly.
        part.write_text(text, encoding="utf-8-sig" if path.suffix == ".csv" else "utf-8", newline="")
        os.replace(part, path)


def _cell(value):
    """An answer that starts with "=" or "-" would run as a formula in a spreadsheet; the quote mark stops that."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _yes_no(value: bool | None) -> str:
    return "yes" if value else "no"


def _json(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
